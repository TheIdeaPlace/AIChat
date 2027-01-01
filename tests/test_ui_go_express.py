"""View, Go to Express (Ctrl+4, #824): to Express, and back to where you were.

The way back is checked by what the next key does, through the window's own key
hook: Enter reads the message you're on or opens the row you're on, Ctrl+Enter
sends the draft. These tests construct windows: run them in the VM or CI only."""
import dataclasses
import threading

import pytest

wx = pytest.importorskip("wx")

from test_ui_express import open_express, replies, row_of, turn_on  # noqa: E402
from test_ui_hidden import env, fake_runner, frame, select, settle  # noqa: F401,E402
import win_events  # noqa: E402
from fake_env import FAKE_COMMANDS, add_transcript, now_ms, pump  # noqa: E402
from markers import msaa  # noqa: E402
from records import assistant_block, text_block, tool_use_block, user_text  # noqa: E402
from thechatplace.claude_cli import TurnEvent  # noqa: E402
from thechatplace.express import EXPRESS_KEY  # noqa: E402
from thechatplace.own_store import OwnSession  # noqa: E402
from thechatplace.ui import main_frame  # noqa: E402
from thechatplace.ui.arrival import SETTLE_AGAIN_MS, SETTLE_MOST_MS, SETTLE_MS  # noqa: E402
from thechatplace.ui.list_accessible import QUIET_S  # noqa: E402

#: Text either side of a tool call is one reply's, so both have its key.
CHAT = [user_text("Probe it"),
        assistant_block(text_block("Looking first."), "a1"),
        assistant_block(tool_use_block("Bash", {"command": "ls"}, "t1"), "a1"),
        assistant_block(text_block("Looked: three files."), "a1"),
        user_text("And now?"),
        assistant_block(text_block("Nothing more."), "a2")]


class Keys:
    """Where the keyboard is, as the hidden window is told, each control given
    the focus, and real key events through the window's hook."""

    def __init__(self, frame, monkeypatch):
        self.frame, self.window, self.given = frame, None, []
        #: What was on screen as each control was given the focus.
        self.seen = []
        names = ("session_list", "chat_list", "express_note", "reply_text", "desktop_note",
                 "send_btn", "attach_list", "activity_check")
        for part in frame.status_parts._parts:
            monkeypatch.setattr(part.control, "SetFocus",
                                lambda p=part: self.give(p.key, p.control))
        for name in names:
            monkeypatch.setattr(getattr(frame, name), "SetFocus", lambda n=name: self.give(n))
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: self.window))

    def give(self, name, window=None):
        self.window = window or getattr(self.frame, name)
        self.given.append(name)
        self.seen.append((self.frame.own_reply.IsShown(), self.frame.express_note_panel.IsShown(),
                          list(self.frame.chat_list.GetStrings())))

    def on(self, name):
        self.window = getattr(self.frame, name)
        self.given.clear()
        self.seen.clear()

    def go(self):
        """Ctrl+4, as its accelerator comes."""
        self.given.clear()
        self.seen.clear()
        self.frame._run_command("go_to_express")

    def press(self, key, ctrl=False):
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(key)
        event.SetControlDown(ctrl)
        self.frame._on_char_hook(event)


@pytest.fixture
def keys(frame, monkeypatch):
    return Keys(frame, monkeypatch)


def open_chat(frame, env, title="Hub probe"):
    replies(env)
    add_transcript(env, "C:\\G\\Scratch", "own-1", CHAT)
    turn_on(frame)
    select(frame, title)
    frame.on_open_session()
    assert loaded(frame, title)


def selections(row):
    """SetSelection's calls for one row: on Linux GTK's cursor, put on it,
    selects it."""
    return [] if wx.Platform == "__WXGTK__" else [row]


def loaded(frame, title):
    return pump(lambda: frame._open is not None and frame._open.title == title
                and frame._chat_loaded and not frame._reader_busy)


def read_by_enter(frame, keys, monkeypatch):
    """The message Enter reads: the one you're on."""
    read = []
    monkeypatch.setattr(frame, "_read_whole_message", lambda m, **kw: read.append(m.text))
    keys.press(wx.WXK_RETURN)
    return read


def test_its_key_is_ctrl_4_and_the_menu_has_it_after_go_to_reply(frame):
    item = frame.menu_items["go_to_express"]
    assert item.GetItemLabel() == "&Go to Express\tCtrl+4"
    ids = [i.GetId() for i in item.GetMenu().GetMenuItems()]
    assert ids.index(item.GetId()) == ids.index(frame.menu_items["go_to_reply"].GetId()) + 1


def test_off_it_says_so_and_leaves_you_where_you_are(frame, env, keys):
    select(frame, "Hub probe")
    frame.on_open_session()
    keys.on("reply_text")
    env["feedback"].clear()
    keys.go()
    assert env["feedback"] == ["Express is off. View, Express turns it on."]
    assert frame._open.title == "Hub probe" and not keys.given and keys.window is frame.reply_text


def test_from_a_message_and_back_to_it(frame, env, keys, monkeypatch):
    """Its key is another message's too, and the chat has grown meanwhile."""
    open_chat(frame, env)
    keys.on("chat_list")
    row = next(i for i, m in enumerate(frame._visible_messages()) if "three files" in m.text)
    twin = next(i for i, m in enumerate(frame._visible_messages()) if "Looking first" in m.text)
    assert frame._chat_keys[row] == frame._chat_keys[twin]
    frame.chat_list.SetSelection(row)
    set_rows = []
    real = frame.chat_list.Set
    names = []
    monkeypatch.setattr(frame.chat_list, "Set", lambda rows: (
        names.append(frame.messages_label.GetLabel()), set_rows.append(list(rows)), real(rows)))
    keys.go()
    assert frame._express_open and frame._open is None
    assert frame.chat_list.GetSelection() == 0 and frame._express_selected() is not None
    # Straight to Express's rows, with the focus, which was there, left alone.
    assert len(set_rows) == 1 and not keys.given
    assert names == ["&Messages in Express:"]  # named before its rows changed
    assert frame.session_list.GetSelection() == frame._list_keys.index(EXPRESS_KEY)
    assert frame.express_note_panel.IsShown() and not frame.own_reply.IsShown()

    add_transcript(env, "C:\\G\\Scratch", "own-1", CHAT + [
        user_text("More?"), assistant_block(text_block("Plenty more."), "a3")])
    env["feedback"].clear()
    selected = []
    select_row = frame.chat_list.SetSelection
    monkeypatch.setattr(frame.chat_list, "SetSelection",
                        lambda n: (selected.append(n), select_row(n)))
    keys.go()
    assert loaded(frame, "Hub probe")
    assert not frame._express_open and not frame.express_note_panel.IsShown()
    # The message only: no loading row, never the newest (#954).
    assert selected == selections(row)
    assert "Messages in Hub probe" in names[1]
    assert not keys.given
    assert [t for t in env["feedback"] if "Loaded" in t] == ["Loaded Hub probe, 7 messages."]
    assert read_by_enter(frame, keys, monkeypatch) == ["Looked: three files."]


class Shown:
    """The window on screen, with the real focus, and what Windows reports of
    its messages list."""

    def __init__(self, frame, rec):
        self.frame, self.rec = frame, rec

    def on(self, control):
        control.SetFocus()
        self.rec.take(None)
        if wx.Window.FindFocus() is not control:
            pytest.skip("the window couldn't take the focus here")

    def go(self):
        self.frame._run_command("go_to_express")


@pytest.fixture
def shown(frame, env):
    open_chat(frame, env)
    frame.Show()
    frame.Raise()
    with win_events.Recorder(lambda: (frame.chat_list.GetHandle(),)) as rec:
        yield Shown(frame, rec)


@msaa
@pytest.mark.parametrize("row", [0, 1])
def test_back_from_a_message_only_its_own_focus_is_reported(shown, frame, row):
    """NVDA read the message twice (#954): "Loading messages…" had been
    reported on the same row just before it."""
    shown.on(frame.chat_list)
    frame.chat_list.SetSelection(row)
    shown.go()
    shown.rec.take(None)
    shown.go()
    assert loaded(frame, "Hub probe")
    assert shown.rec.take(("focus",)) == [("focus", row + 1)]
    assert frame.chat_list.GetSelection() == row


@msaa
@pytest.mark.parametrize("row", [0, 1])
def test_back_from_the_note_the_focus_comes_once_to_the_message(shown, frame, slow, row):
    """From the note, the focus waits there until the chat is read, then comes
    to the message you were on: one report on it, and none of an empty list
    or of another message (#954)."""
    hold, gate = slow
    shown.on(frame.chat_list)
    frame.chat_list.SetSelection(row)
    shown.go()
    shown.on(frame.express_note)
    hold()
    shown.go()
    assert wx.Window.FindFocus() is frame.express_note and frame.express_note_panel.IsShown()
    assert frame.chat_list.GetCount() == 0 and shown.rec.take(("focus",)) == []
    gate.set()
    assert loaded(frame, "Hub probe")
    assert wx.Window.FindFocus() is frame.chat_list and not frame.express_note_panel.IsShown()
    assert shown.rec.take(("focus",)) == [("focus", 0), ("focus", row + 1)]
    assert frame.chat_list.GetSelection() == row


@msaa
def test_enter_on_a_chat_brings_the_focus_after_its_messages(shown, frame, slow):
    hold, gate = slow
    shown.on(frame.session_list)
    frame.unload_session()
    hold()
    select(frame, "Hub probe")
    shown.rec.take(None)
    frame.on_open_session()
    assert wx.Window.FindFocus() is frame.session_list and shown.rec.take(("focus",)) == []
    gate.set()
    assert loaded(frame, "Hub probe")
    assert wx.Window.FindFocus() is frame.chat_list
    newest = frame.chat_list.GetSelection()
    assert newest == frame.chat_list.GetCount() - 1
    assert shown.rec.take(("focus",)) == [("focus", 0), ("focus", newest + 1)]


@msaa
def test_going_into_a_chat_still_loading_reads_as_loading_then_its_message(shown, frame, slow,
                                                                           monkeypatch):
    """Ctrl+2 while it loads. The messages wait until that arrival has been
    dealt with, and another chat opened meanwhile doesn't wait for them."""
    hold, gate = slow
    later = []
    monkeypatch.setattr(frame, "_later", lambda ms, call, *args: later.append(
        (ms, lambda: call(*args))))
    monkeypatch.setattr(frame.chat_rows.arrival, "_later", frame._later)
    shown.on(frame.session_list)
    frame.unload_session()
    hold()
    select(frame, "Hub probe")
    frame.on_open_session()
    shown.rec.take(None)
    frame.focus_messages()
    acc = frame.chat_list._hub_accessible
    assert acc.GetName(1) == (wx.ACC_OK, "Loading messages…")
    acc.GetDescription(1)  # as NVDA asks when it reads the row
    assert shown.rec.take(("focus",)) == [("focus", 0), ("focus", 1)]
    gate.set()
    assert pump(lambda: frame._chat_arrival.ready) and frame.chat_list.GetCount() == 0
    say, settled = later
    say[1]()  # read, and only waiting to go in: not said
    settled[1]()
    assert frame._chat_loaded and frame.chat_list.GetCount() > 1
    assert shown.rec.take(("focus",)) == [("focus", frame.chat_list.GetCount())]


@msaa
@pytest.mark.parametrize("reader, waits", [
    ("reads it at the second look", SETTLE_MS + SETTLE_AGAIN_MS),
    ("asks nothing", SETTLE_MS),
    ("asked, and stopped", SETTLE_MS),
    ("never stops asking", SETTLE_MOST_MS)])
def test_messages_wait_for_a_screen_reader_on_its_way_to_the_loading_list(
        shown, frame, slow, monkeypatch, reader, waits):
    """NVDA reads what's round the list first, a dialog that has just opened
    say (Connected Tools, #861), and asks the empty row's name on the way, so
    only its description says the row has been read."""
    hold, gate = slow
    later = []
    monkeypatch.setattr(frame.chat_rows.arrival, "_later",
                        lambda ms, call: later.append((ms, call)))
    shown.on(frame.session_list)
    frame.unload_session()
    hold()
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.focus_messages()
    gate.set()
    assert pump(lambda: frame._chat_arrival.ready)
    acc = frame.chat_list._hub_accessible
    waited = 0
    while later:
        assert frame.chat_list.GetCount() == 0
        ms, call = later.pop(0)
        waited += ms
        if reader != "asks nothing":
            assert acc.GetName(1) == (wx.ACC_OK, "Loading messages…")
        if reader == "reads it at the second look" and waited > SETTLE_MS:
            acc.GetDescription(1)
        if reader == "asked, and stopped":
            acc._asked_at -= QUIET_S
        call()
    assert waited == waits
    assert frame._chat_loaded and frame.chat_list.GetCount() > 1


@msaa
def test_a_chat_opened_while_another_waits_to_go_in_is_read_at_once(shown, frame, slow,
                                                                    monkeypatch):
    """Ctrl+2 into a loading chat, whose messages then wait for that arrival's
    timer, and another chat opened before it fires."""
    hold, gate = slow
    later = []
    real = frame._later
    monkeypatch.setattr(frame, "_later", lambda ms, call, *args: (
        later.append(lambda: call(*args)) if ms == SETTLE_MS else real(ms, call, *args)))
    monkeypatch.setattr(frame.chat_rows.arrival, "_later", frame._later)
    other = next(s for s in frame._snapshot.sessions if s.title == "Quiet one")
    shown.on(frame.session_list)
    frame.unload_session()
    hold()
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.focus_messages()
    assert len(later) == 1
    gate.set()
    assert pump(lambda: frame._chat_arrival.ready)
    assert frame._reader_busy and frame.chat_list.GetCount() == 0
    frame.open_session(other)
    assert not frame._chat_arrival.ready and frame._chat_refresh_pending is False
    assert loaded(frame, "Quiet one")
    rows = list(frame.chat_list.GetStrings())
    later[0]()  # the first chat's timer, late: nothing of it comes
    assert frame._open is other and list(frame.chat_list.GetStrings()) == rows


# -- the reply box, and what goes as a chat opens (#954's review) ------------------------


def chat(frame, title):
    return next(s for s in frame._snapshot.sessions if s.title == title)


def another_of_your_own(frame, env):
    add_transcript(env, "C:\\G\\Scratch", "own-2", CHAT)
    frame.store.add(OwnSession("own-2", "Second one", "C:\\G\\Scratch", last_activity_ms=now_ms()))
    return frame.store.get("own-2").to_info()


def activate(frame, active):
    frame.IsActive = lambda: active  # a hidden window's own answer means nothing
    frame._on_activate(wx.ActivateEvent(wx.wxEVT_ACTIVATE, active))


@pytest.mark.parametrize("control", ["reply_text", "send_btn", "attach_list"])
def test_another_chat_opening_takes_you_out_of_the_reply_box_at_once(frame, env, keys, slow,
                                                                     control):
    """A chat that opens by itself (a new Codex chat that's ready) while you
    type: the rest of it must not go into, or be sent to, that chat."""
    open_chat(frame, env)
    second = another_of_your_own(frame, env)
    keys.on(control)
    frame.reply_text.SetValue("for the first")
    frame.open_session(second)
    assert keys.given == ["chat_list"] and not frame._chat_loaded
    if keys.window is frame.reply_text:     # more typed goes where the focus is
        frame.reply_text.AppendText(" and more")
    keys.press(ord("M"))
    assert loaded(frame, "Second one")
    assert frame.reply_text.GetValue() == "" and frame.own_reply.IsShown()
    assert frame._drafts["own-1"] == "for the first"
    assert keys.given == ["chat_list"]
    frame.open_session(chat(frame, "Hub probe"))
    assert frame.reply_text.GetValue() == "for the first"


def test_a_read_only_chat_opening_from_the_reply_box_keeps_the_draft(frame, env, keys):
    open_chat(frame, env)
    keys.on("reply_text")
    frame.reply_text.SetValue("for the first")
    frame.open_session(chat(frame, "Quiet one"))
    assert keys.given == ["chat_list"]
    assert frame.desktop_reply.IsShown() and not frame.own_reply.IsShown()
    keys.press(ord("M"))
    assert loaded(frame, "Quiet one")
    assert keys.given == ["chat_list"]
    frame.open_session(chat(frame, "Hub probe"))
    assert frame.reply_text.GetValue() == "for the first"


def test_the_chat_youre_replying_to_opened_again_leaves_you_in_its_reply_box(frame, env, keys):
    """Find in All Sessions on it before it's loaded, or a relay to it: the
    same chat, so the same reply box (#954's review)."""
    open_chat(frame, env)
    keys.on("reply_text")
    frame.reply_text.SetValue("for this one")
    frame.open_session(chat(frame, "Hub probe"))
    assert keys.given == [] and keys.window is frame.reply_text
    assert loaded(frame, "Hub probe")
    assert keys.given == [] and frame.reply_text.GetValue() == "for this one"


class _OpensAnother:
    """A dialog over the reply box, during which another chat opens by
    itself (a new Codex chat that's ready): it has the focus while it's up."""
    def __init__(self, frame, keys, other, answer):
        self.frame, self.keys, self.other, self.answer = frame, keys, other, answer

    class _Dialog:
        def GetTopLevelParent(self):
            return self

    def show(self, _dialog):
        self.keys.window = self._Dialog()
        self.frame.open_session(self.other)
        self.keys.window = None  # back to the window, which says where to go
        return self.answer


def _nothing_hidden_has_the_focus(frame, keys):
    assert keys.window is frame.chat_list and frame._control_there(keys.window)


@pytest.mark.parametrize("answer", [wx.ID_OK, wx.ID_CANCEL])
def test_a_command_picked_as_another_chat_opens_isnt_put_in_its_reply_box(
        frame, env, keys, monkeypatch, answer):
    open_chat(frame, env)
    second = another_of_your_own(frame, env)
    frame._commands[main_frame._folder_key(frame._open.cwd)] = FAKE_COMMANDS
    opens = _OpensAnother(frame, keys, second, answer)

    class Picker(main_frame.CommandPickerDialog):
        def ShowModal(self):
            self.chosen = FAKE_COMMANDS[0]
            return opens.show(self)
    monkeypatch.setattr(main_frame, "CommandPickerDialog", Picker)
    keys.on("reply_text")
    frame.reply_text.SetValue("for the first")
    frame.on_insert_command()
    _nothing_hidden_has_the_focus(frame, keys)
    assert frame._open.key == second.key and frame.reply_text.GetValue() == ""
    assert frame._drafts["own-1"] == "for the first"


@pytest.mark.parametrize("answer", [wx.ID_OK, wx.ID_CANCEL])
def test_files_picked_as_another_chat_opens_arent_attached_to_it(
        frame, env, keys, monkeypatch, tmp_path, answer):
    open_chat(frame, env)
    second = another_of_your_own(frame, env)
    picked = tmp_path / "note.txt"
    picked.write_text("note", encoding="utf-8")
    opens = _OpensAnother(frame, keys, second, answer)

    class Files:
        def __init__(self, *args, **kwargs):
            pass

        def ShowModal(self):
            return opens.show(self)

        def GetPaths(self):
            return [str(picked)]

        def Destroy(self):
            pass
    monkeypatch.setattr(wx, "FileDialog", Files)
    keys.on("reply_text")
    frame.on_attach_files()
    _nothing_hidden_has_the_focus(frame, keys)
    assert frame._open.key == second.key
    assert not frame._attachments.get("own-1") and not frame._attachments.get("own-2")


@pytest.mark.parametrize("answer", [wx.ID_OK, wx.ID_CANCEL])
def test_a_prompt_named_as_another_chat_opens_is_neither_saved_nor_sent(
        frame, env, keys, monkeypatch, fake_runner, answer):
    open_chat(frame, env)
    second = another_of_your_own(frame, env)
    opens = _OpensAnother(frame, keys, second, answer)

    class Name:
        def __init__(self, *args, **kwargs):
            pass

        def GetChildren(self):
            return []

        def SetMaxLength(self, _length):
            pass

        def ShowModal(self):
            return opens.show(self)

        def GetValue(self):
            return "Named"

        def Destroy(self):
            pass
    monkeypatch.setattr(wx, "TextEntryDialog", Name)
    keys.on("reply_text")
    frame.reply_text.SetValue("for the first")
    before = len(frame.prompts)
    frame.on_send_and_save()
    _nothing_hidden_has_the_focus(frame, keys)
    assert frame._open.key == second.key and frame.reply_text.GetValue() == ""
    assert frame._drafts["own-1"] == "for the first" and not fake_runner.instances
    assert len(frame.prompts) == before


def test_cancelling_a_dialog_in_a_read_only_chat_never_focuses_a_hidden_box(frame, env, keys,
                                                                           monkeypatch):
    open_chat(frame, env)
    opens = _OpensAnother(frame, keys, chat(frame, "Quiet one"), wx.ID_CANCEL)

    class Name:
        def __init__(self, *args, **kwargs):
            pass

        def GetChildren(self):
            return []

        def SetMaxLength(self, _length):
            pass

        def ShowModal(self):
            return opens.show(self)

        def Destroy(self):
            pass
    monkeypatch.setattr(wx, "TextEntryDialog", Name)
    keys.on("reply_text")
    frame.reply_text.SetValue("for the first")
    frame.on_send_and_save()
    assert not frame.own_reply.IsShown()
    _nothing_hidden_has_the_focus(frame, keys)


@pytest.mark.parametrize("to", ["Second one", "Quiet one"])
@pytest.mark.parametrize("before_its_read", [False, True])
def test_a_chat_opening_while_youre_away_from_the_reply_box(frame, env, keys, slow, to,
                                                            before_its_read):
    """Another window or a dialog has the focus. It isn't taken, and coming
    back is to the messages, not to the box that's the other chat's now."""
    open_chat(frame, env)
    other = another_of_your_own(frame, env) if to == "Second one" else chat(frame, to)
    keys.on("reply_text")
    frame.reply_text.SetValue("for the first")
    activate(frame, False)
    keys.window = None
    frame.open_session(other)
    assert not keys.given and frame.own_reply.IsShown()
    if not before_its_read:
        assert loaded(frame, to)
        assert not keys.given and frame.own_reply.IsShown()
    activate(frame, True)
    assert keys.given == ["chat_list"]
    assert frame.own_reply.IsShown() == (to == "Second one")
    assert loaded(frame, to)
    assert keys.given == ["chat_list"] and frame._drafts["own-1"] == "for the first"
    activate(frame, True)
    assert keys.given == ["chat_list"]      # once


@pytest.mark.parametrize("away", ["another window", "a dialog"])
@pytest.mark.parametrize("start", ["express_note", "session_list"])
def test_away_as_the_chat_loads_the_note_waits_for_you(frame, env, keys, slow, monkeypatch,
                                                       away, start):
    """wx gives the focus back to what had it, so Express's note can't be
    hidden until you're back and have been taken from it."""
    open_chat(frame, env)
    keys.on("chat_list")
    keys.go()
    keys.on(start)
    hold, gate = slow
    hold()
    frame.open_session(chat(frame, "Hub probe"))
    activate(frame, False)
    dialog = wx.Dialog(frame) if away == "a dialog" else None
    up = [dialog]
    monkeypatch.setattr(frame, "_open_modal", lambda: up[0])
    keys.window = dialog
    gate.set()
    assert loaded(frame, "Hub probe")
    assert not keys.given
    assert frame.express_note_panel.IsShown() == (start == "express_note")
    up[0] = keys.window = None
    if dialog is not None:
        dialog.Destroy()
    activate(frame, True)
    assert keys.given == (["chat_list"] if start == "express_note" else [])
    assert not frame.express_note_panel.IsShown() and not frame._hide_on_arrival


@msaa
@pytest.mark.parametrize("modal", [False, True])
@pytest.mark.parametrize("start", ["reply_text", "express_note"])
def test_back_from_a_real_window_the_focus_is_in_the_messages(shown, frame, slow, start, modal):
    """With wx giving the focus back itself, as another window or a dialog of
    the app's closes, and the chat read meanwhile."""
    hold, gate = slow
    if start == "express_note":
        shown.on(frame.chat_list)
        shown.go()
    shown.on(getattr(frame, start))
    title = "Hub probe" if start == "express_note" else "Quiet one"
    hold()
    seen = []

    def meanwhile(over):
        try:
            box.SetFocus()
            seen.append(pump(lambda: wx.Window.FindFocus() is box, timeout=1))
            frame.open_session(chat(frame, title))
            gate.set()
            seen.append(loaded(frame, title))
            seen.append(wx.Window.FindFocus() is box)  # not taken
        finally:
            if modal:
                over.EndModal(wx.ID_CANCEL)
    over = wx.Dialog(frame, title="Over") if modal else wx.Frame(None, title="Over")
    box = wx.TextCtrl(over)
    if modal:
        wx.CallLater(100, meanwhile, over)
        over.ShowModal()
    else:
        over.Show()
        over.Raise()
        meanwhile(over)
    over.Destroy()
    frame.Raise()
    if not seen[0]:
        pytest.skip("the other window couldn't take the focus here")
    assert seen == [True, True, True]
    assert pump(lambda: wx.Window.FindFocus() is frame.chat_list, timeout=3), \
        wx.Window.FindFocus()
    gone = frame.own_reply if start == "reply_text" else frame.express_note_panel
    assert not gone.IsShown()
    assert not frame._hide_on_arrival and not frame._leave_on_return


def test_back_before_the_chat_is_read_you_stay_in_the_note_until_it_is(frame, env, keys, slow):
    open_chat(frame, env)
    keys.on("chat_list")
    keys.go()
    keys.on("express_note")
    hold, gate = slow
    hold()
    keys.go()
    activate(frame, False)
    keys.window = None
    activate(frame, True)
    assert not keys.given and frame.express_note_panel.IsShown()
    keys.window = frame.express_note        # as wx gives it back
    gate.set()
    assert loaded(frame, "Hub probe")
    assert keys.given == ["chat_list"] and not frame.express_note_panel.IsShown()


@pytest.mark.parametrize("how", ["rebuilt meanwhile", "its line there already"])
def test_a_chat_with_no_transcript_ends_its_loading(frame, env, keys, monkeypatch, how):
    """Left loading, the focus was taken there at some later moment."""
    open_chat(frame, env)
    keys.on("session_list")
    monkeypatch.setattr(frame.sessions, "open_reader", lambda info: None)
    monkeypatch.setattr(frame, "_refresh_chat", lambda: None)
    frame.open_session(chat(frame, "Hub probe"))
    if how == "rebuilt meanwhile":
        frame._rebuild_chat_list()
        assert frame.chat_list.GetCount() == 0      # nothing until it's read
    else:
        frame._missing_reader(frame._open_generation)
        line = frame.chat_list.GetString(0)
        keys.on("session_list")
        frame.open_session(chat(frame, "Hub probe"))
        frame.chat_list.Set([line])
    frame._missing_reader(frame._open_generation)
    assert not frame._chat_arrival.loading and frame.chat_list.GetCount() == 1
    assert keys.given == ["chat_list"]


@msaa
def test_the_focus_gone_before_the_chat_loads_nothing_is_reported(shown, frame, slow):
    hold, gate = slow
    shown.on(frame.chat_list)
    frame.chat_list.SetSelection(0)
    shown.go()
    hold()
    shown.go()
    assert frame.chat_list.GetCount() == 0
    frame.reply_text.SetFocus()
    shown.rec.take(None)
    gate.set()
    assert loaded(frame, "Hub probe")
    assert shown.rec.take(("focus",)) == []
    assert frame.chat_list.GetSelection() == 0
    frame.chat_list.SetFocus()
    assert shown.rec.take(("focus",)) == [("focus", 0), ("focus", 1)]


@pytest.fixture
def delayed(frame, monkeypatch):
    """The window's delayed calls, run when the test says: no event loop here."""
    calls = []
    monkeypatch.setattr(frame, "_later", lambda ms, call, *args: calls.append(
        (ms, lambda: call(*args))))

    def run():
        due, calls[:] = list(calls), []
        for _ms, call in due:
            call()
    return run


def said_loading(env):
    return [t for t in env["feedback"] if t.startswith("Loading messages")]


@pytest.mark.parametrize("start", ["chat_list", "express_note"])
def test_a_chat_slow_to_load_says_so_once_from_its_messages(frame, env, keys, slow, delayed,
                                                            start):
    open_chat(frame, env)
    keys.on("chat_list")
    frame.chat_list.SetSelection(1)
    keys.go()
    keys.on(start)
    hold, gate = slow
    hold()
    env["feedback"].clear()
    keys.go()
    assert keys.window is getattr(frame, start) and not keys.given
    assert frame.chat_list.GetCount() == 0 and said_loading(env) == []
    delayed()
    assert said_loading(env) == ["Loading messages…"]
    delayed()
    gate.set()
    assert loaded(frame, "Hub probe")
    assert keys.window is frame.chat_list
    delayed()  # too late: nothing said, and you stay on the message
    assert frame.chat_list.GetSelection() == 1 and len(said_loading(env)) == 1


def test_loading_isnt_said_once_you_have_moved_on(frame, env, keys, slow, delayed):
    open_chat(frame, env)
    keys.on("chat_list")
    keys.go()
    hold, gate = slow
    hold()
    keys.go()
    keys.on("session_list")
    delayed()
    assert said_loading(env) == []
    gate.set()
    assert loaded(frame, "Hub probe") and not keys.given


@pytest.mark.parametrize("how", ["typed", "moved", "left the window", "a dialog"])
def test_the_focus_isnt_taken_from_you_as_the_chat_loads(frame, env, keys, slow, delayed,
                                                         monkeypatch, how):
    """Enter on a chat slow to load, then you do something else. Loading isn't
    said, and you stay where you are, on the message once you go to it."""
    open_chat(frame, env)
    keys.on("session_list")
    frame.unload_session()
    hold, gate = slow
    hold()
    env["feedback"].clear()
    select(frame, "Hub probe")
    keys.press(wx.WXK_RETURN)
    keys.press(wx.WXK_CONTROL)  # to quiet the screen reader: not doing something else
    assert frame._chat_arrival.coming
    if how == "typed":
        keys.press(ord("Q"))
    elif how == "moved":
        keys.window = frame.new_btn
    elif how == "left the window":
        frame._on_activate(wx.ActivateEvent(wx.wxEVT_ACTIVATE, False))
    else:
        monkeypatch.setattr(frame, "_open_modal", lambda: object())
    if how != "a dialog":
        delayed()
        assert said_loading(env) == []
    gate.set()
    assert loaded(frame, "Hub probe")
    assert not keys.given
    assert frame.chat_list.GetSelection() == frame.chat_list.GetCount() - 1


def test_enter_again_while_a_chat_loads_still_takes_you_there(frame, env, keys, slow):
    open_chat(frame, env)
    keys.on("session_list")
    frame.unload_session()
    hold, gate = slow
    hold()
    select(frame, "Hub probe")
    env["feedback"].clear()
    keys.press(wx.WXK_RETURN)
    keys.press(wx.WXK_RETURN)
    assert not keys.given and env["feedback"] == []
    gate.set()
    assert loaded(frame, "Hub probe") and keys.given == ["chat_list"]


def test_a_key_in_the_note_doesnt_leave_you_in_it_once_its_gone(frame, env, keys, slow):
    """The note goes with Express, so there's nowhere to stay."""
    open_chat(frame, env)
    keys.on("chat_list")
    keys.go()
    keys.on("express_note")
    hold, gate = slow
    hold()
    keys.go()
    keys.press(wx.WXK_DOWN)
    gate.set()
    assert loaded(frame, "Hub probe")
    assert keys.given == ["chat_list"] and not frame.express_note_panel.IsShown()


def test_find_in_all_sessions_message_is_the_first_one_selected(frame, env, keys, monkeypatch):
    """Not the newest and then the one found (#954)."""
    from thechatplace.search import Match
    open_chat(frame, env)
    keys.on("session_list")
    first = frame._visible_messages()[0]
    key = frame._open.key
    frame.unload_session()
    selected = []
    select_row = frame.chat_list.SetSelection
    monkeypatch.setattr(frame.chat_list, "SetSelection",
                        lambda n: (selected.append(n), select_row(n)))
    env["feedback"].clear()
    frame._go_to_match(Match(key, "Hub probe", first.key, "You", "", "Probe it", 0))
    assert loaded(frame, "Hub probe")
    assert selected == selections(0) and keys.given == ["chat_list"]
    assert env["feedback"][-1].startswith("Loaded Hub probe. Message 1 of ")


def test_loading_isnt_said_for_a_chat_left_for_another(frame, env, keys, slow, delayed):
    """Its delayed call finds another chat open: that one's own call says it,
    if it's slow too."""
    open_chat(frame, env)
    keys.on("chat_list")
    hold, gate = slow
    hold()
    frame.open_session(frame._open)
    other = next(s for s in frame._snapshot.sessions if s.title == "Quiet one")
    frame.open_session(other)
    first, second = frame._open_generation - 1, frame._open_generation
    frame._say_loading(first)
    assert said_loading(env) == []
    frame._say_loading(second)
    assert said_loading(env) == ["Loading messages…"]
    gate.set()
    assert loaded(frame, "Quiet one")
    delayed()
    assert len(said_loading(env)) == 1 and frame.chat_list.GetSelection() >= 0


@pytest.mark.parametrize("kind", ["fails", "empty"])
def test_a_chat_that_fails_or_has_nothing_ends_its_loading(frame, env, keys, delayed,
                                                           monkeypatch, kind):
    from thechatplace.transcript import Transcript
    open_chat(frame, env)
    keys.on("chat_list")

    class Reader:
        transcript = Transcript(messages=[])

        def refresh(self):
            if kind == "fails":
                raise OSError("unreadable")
            return True
    monkeypatch.setattr(frame.sessions, "open_reader", lambda info: Reader())
    frame.open_session(frame._open)
    assert frame.chat_list.GetCount() == 0
    assert loaded(frame, "Hub probe")
    delayed()
    assert said_loading(env) == []
    assert frame.chat_list.GetCount() == 1 and frame.chat_list.GetSelection() == 0
    assert frame.chat_list.GetString(0).startswith(
        "Couldn't read" if kind == "fails" else "No messages yet")
    # From somewhere else, the focus comes to that line.
    keys.on("session_list")
    frame.open_session(frame._open)
    assert not keys.given
    assert loaded(frame, "Hub probe")
    assert keys.given == ["chat_list"] and frame.chat_list.GetSelection() == 0


def test_a_message_whose_reply_has_one_part_left_lands_on_it(frame, env, keys, monkeypatch):
    open_chat(frame, env)
    keys.on("chat_list")
    frame.chat_list.SetSelection(1)
    keys.go()
    add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("Compacted")] + CHAT[3:])
    keys.go()
    assert loaded(frame, "Hub probe")
    assert read_by_enter(frame, keys, monkeypatch) == ["Looked: three files."]


def test_a_message_gone_altogether_lands_on_the_newest(frame, env, keys, monkeypatch):
    open_chat(frame, env)
    keys.on("chat_list")
    frame.chat_list.SetSelection(1)
    keys.go()
    add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("Compacted")] + CHAT[4:])
    keys.go()
    assert loaded(frame, "Hub probe")
    assert read_by_enter(frame, keys, monkeypatch) == ["Nothing more."]


@pytest.mark.parametrize("said", ["Looking first.", "Looked: three files."])
def test_messages_moved_down_still_tell_two_with_one_key_apart(frame, env, keys, monkeypatch,
                                                               said):
    """An agent conversation can gain an earlier row: in the message's place
    is then its twin, the other part of the same reply."""
    open_chat(frame, env)
    keys.on("chat_list")
    frame.chat_list.SetSelection(next(i for i, m in enumerate(frame._visible_messages())
                                      if m.text == said))
    keys.go()
    add_transcript(env, "C:\\G\\Scratch", "own-1",
                   [user_text(f"Earlier {n}") for n in range(2)] + CHAT)
    keys.go()
    assert loaded(frame, "Hub probe")
    assert read_by_enter(frame, keys, monkeypatch) == [said]


def test_an_agent_conversation_members_own_chat_opens_again(frame, env, keys, monkeypatch):
    """Opened from Agent Conversation Members: it has no row of its own."""
    replies(env)
    turn_on(frame)
    info = frame.store.get("own-1").to_info()
    frame._snapshot.sessions[:] = [s for s in frame._snapshot.sessions if s.key != info.key]
    monkeypatch.setattr(frame.agents, "containing", lambda provider, native: object())
    frame.open_session(info)
    frame.reply_text.SetValue("Half typed")
    keys.on("reply_text")
    keys.go()
    keys.go()
    assert frame._open.key == info.key and keys.given == ["reply_text"]
    assert frame.reply_text.GetValue() == "Half typed"


@pytest.mark.parametrize("part", ["api_credits", "context"])
def test_from_a_status_bar_button_that_goes_the_focus_moves_once(frame, env, keys, monkeypatch,
                                                                 part):
    """Express has neither button: hidden while you were on one, it passed
    the focus to the part beside it."""
    open_chat(frame, env)
    frame.status_parts.set(part, "Something here")
    keys.window = frame.status_parts.get(part)
    keys.go()
    assert keys.given == ["chat_list"] and not frame.status_parts.get(part).IsShown()
    keys.go()
    assert keys.given == ["message"]  # the button isn't there yet: the bar's first part


def test_alt_enter_in_express_is_the_chats_properties(frame, env, keys, monkeypatch):
    """It said "No message selected." (found by Orca's steps, on every platform)."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Blocked one")
    keys.on("chat_list")
    shown = []
    monkeypatch.setattr(frame, "_show_properties", lambda title, *a, **k: shown.append(title))
    env["feedback"].clear()
    frame._run_command("properties")
    assert pump(lambda: shown)
    assert shown == ["Properties of Blocked one"] and not env["feedback"]


def test_held_down_the_key_goes_one_way_once(frame, env, keys, monkeypatch):
    """Its repeats are taken before the menu's accelerator can have them."""
    open_chat(frame, env)
    keys.on("reply_text")

    from thechatplace.ui import gtk_a11y
    monkeypatch.setattr(gtk_a11y, "IS_LINUX", False)  # its own way is below

    class Event(wx.KeyEvent):
        repeat = True

        def IsAutoRepeat(self):
            return self.repeat

    def press(repeat, key="4"):
        event = Event(wx.wxEVT_CHAR_HOOK)
        event.repeat = repeat
        event.SetKeyCode(ord(key))
        event.SetControlDown(True)
        frame._on_char_hook(event)
        return event.GetSkipped()  # on to the accelerator
    assert press(False) and not press(True)
    assert press(True, "3")  # the others give the same result each time
    frame.keymap._changes["go_to_express"] = "Ctrl+5"  # your own key for it
    assert press(True) and not press(True, "5")
    frame.keymap._changes.clear()


def test_a_queued_message_is_only_the_same_one(frame, env, keys, fake_runner, monkeypatch):
    """Queued messages are numbered: the first, sent meanwhile, isn't the next."""
    open_chat(frame, env)
    frame._runners["own-1"] = fake_runner([], "", "", None)
    frame._queued["own-1"] = ["First in line", "Second in line"]
    frame._rebuild_chat_list()
    keys.on("chat_list")
    frame.chat_list.SetSelection(frame.chat_list.GetCount() - 2)
    keys.go()
    keys.go()
    assert loaded(frame, "Hub probe")
    assert frame.chat_list.GetSelection() == frame.chat_list.GetCount() - 2
    assert frame._selected_message().text == "First in line"
    keys.go()
    frame._queued["own-1"] = ["Second in line"]
    keys.go()
    assert loaded(frame, "Hub probe")
    assert frame._selected_message().text == "Nothing more."
    frame._queued.clear()
    frame._runners.clear()


def test_from_the_reply_box_and_back_to_the_draft(frame, env, keys, fake_runner):
    open_chat(frame, env)
    frame._attachments["own-1"] = [str(env["tmp"] / "notes.txt")]
    frame.reply_text.SetValue("Ship it today")
    frame.reply_text.SetInsertionPoint(4)
    keys.on("reply_text")
    keys.go()
    # One move, to Express's rows, made while the reply box was still there
    # to leave: hiding it first dropped the focus wherever the system liked.
    assert keys.given == ["chat_list"]
    own_shown, _note, rows = keys.seen[0]
    assert own_shown and len(rows) == 3 and "Loading" not in rows[0]
    assert not frame.own_reply.IsShown()
    keys.go()
    assert keys.given == ["reply_text"]
    assert keys.seen[0][0]  # shown before it's given the focus
    # Nothing changed in the list you were in until the focus had left it.
    assert keys.seen[0][2] == rows
    assert not frame.express_note_panel.IsShown()
    assert frame.reply_text.GetValue() == "Ship it today"
    assert frame.reply_text.GetInsertionPoint() == 4
    assert frame._attachments["own-1"] and frame.attach_list.IsShown()
    frame._attachments.clear()
    assert loaded(frame, "Hub probe")
    assert keys.given == ["reply_text"]  # the messages loading took nothing
    frame.reply_text.WriteText("X")  # what typing does: at the cursor
    keys.press(wx.WXK_RETURN, ctrl=True)
    assert fake_runner.instances[-1].prompt == "ShipX it today"


def test_from_the_note_on_replying_in_express_back_to_the_reply_box(frame, env, keys):
    open_chat(frame, env)
    keys.on("reply_text")
    keys.go()
    keys.on("express_note")
    keys.go()
    assert keys.given == ["reply_text"]
    assert keys.seen[0][1]  # the note was hidden only once the focus had left it
    assert not frame.express_note_panel.IsShown()


def test_from_the_session_list_and_back_to_its_row(frame, env, keys, monkeypatch):
    """The list is on another chat than the open one."""
    open_chat(frame, env)
    select(frame, "Quiet one")
    quiet = frame._list_keys[frame.session_list.GetSelection()]
    keys.on("session_list")
    keys.go()
    assert keys.given == ["chat_list"] and frame._express_open
    moves, move = [], frame.session_list.SetSelection
    monkeypatch.setattr(frame.session_list, "SetSelection", lambda n: (moves.append(n), move(n)))
    keys.go()
    assert keys.given == ["session_list"] and frame._open.title == "Hub probe"
    # Not by way of the open chat's row. (On Linux GTK's cursor selects it.)
    assert moves == [frame._list_keys.index(quiet)] or (
        wx.Platform == "__WXGTK__" and moves == [])
    assert frame._list_keys[frame.session_list.GetSelection()] == quiet
    assert loaded(frame, "Hub probe") and keys.given == ["session_list"]
    keys.press(wx.WXK_RETURN)
    assert frame._open.title == "Quiet one"


def test_a_row_that_has_left_the_view_gives_the_open_chats(frame, env, keys):
    open_chat(frame, env)
    select(frame, "Quiet one")
    keys.on("session_list")
    keys.go()
    frame._set_session_search("Hub")
    keys.on("chat_list")
    keys.go()
    assert frame._list_keys[frame.session_list.GetSelection()] == "own:own-1"


def test_with_nothing_loaded_it_goes_back_to_the_row(frame, env, keys):
    replies(env)
    turn_on(frame)
    select(frame, "Quiet one")
    keys.on("session_list")
    keys.go()
    assert frame._express_open and keys.given == ["chat_list"]
    keys.go()
    assert keys.given == ["session_list"]
    assert frame._express_open  # it stays in the messages, as after Escape
    keys.press(wx.WXK_RETURN)
    assert frame._open.title == "Quiet one"


def test_from_elsewhere_with_express_open_it_goes_in_and_back(frame, env, keys):
    replies(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Quiet one")
    keys.on("activity_check")
    keys.go()
    assert keys.given == ["chat_list"] and frame.chat_list.GetSelection() == 0
    keys.go()
    assert keys.given == ["activity_check"] and frame._express_open


def test_opened_by_its_row_there_is_nowhere_to_go_back_to(frame, env, keys):
    open_chat(frame, env)
    keys.on("reply_text")
    keys.go()
    keys.press(wx.WXK_ESCAPE)
    assert keys.window is frame.session_list
    keys.press(wx.WXK_RETURN)  # Express, by its row
    keys.on("chat_list")
    keys.go()
    assert keys.given == ["session_list"] and frame._open is None
    assert frame.session_list.GetSelection() == frame._list_keys.index(EXPRESS_KEY)


@pytest.mark.skipif(wx.Platform != "__WXGTK__", reason="wxGTK never says a key is repeating")
def test_held_down_on_linux_the_key_is_asked_after_until_its_let_go(frame, env, keys,
                                                                    monkeypatch):
    open_chat(frame, env)
    keys.on("reply_text")
    down = [True]
    asked = []
    monkeypatch.setattr(wx, "GetKeyState", lambda code: asked.append(code) or down[0])

    def press():
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(ord("4"))
        event.SetControlDown(True)
        frame._on_char_hook(event)
        return event.GetSkipped()
    assert press() and not press()
    assert pump(lambda: len(asked) > 1) and not press()
    down[0] = False
    assert pump(lambda: frame._express_held is None)
    assert press()
    assert pump(lambda: frame._express_held is None)
    assert set(asked) == {ord("4")}


@pytest.mark.parametrize("linux, by, does", [
    (True, ("enter", ()), "open"), (True, ("enter", ("Shift",)), "read"),
    (True, ("enter", ("Alt",)), "properties"), (True, ("enter", ("Ctrl",)), None),
    (True, ("key", ()), None), (True, ("mouse", ()), "open"), (True, None, "open"),
    (False, None, "read")])
def test_linux_enter_in_express_opens_the_chat(frame, env, monkeypatch, linux, by, does):
    """GTK's list turns Enter, and Space, into a double-click, before the
    window's hook. Real ones are in tools/orca_speech.py."""
    from thechatplace.ui import gtk_a11y
    replies(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Blocked one")
    did = []
    monkeypatch.setattr(gtk_a11y, "IS_LINUX", linux)
    monkeypatch.setattr(gtk_a11y, "activated_by", lambda: by)
    monkeypatch.setattr(frame, "_run_command", did.append)
    # Only recorded: the rest of the window isn't Linux's here.
    monkeypatch.setattr(frame, "express_read_reply", lambda: did.append("read"))
    monkeypatch.setattr(frame, "express_open_chat", lambda: did.append("open"))
    frame.chat_list.ProcessEvent(wx.CommandEvent(wx.wxEVT_LISTBOX_DCLICK,
                                                 frame.chat_list.GetId()))
    assert did == ([does] if does else [])


def test_a_chat_opened_from_express_is_where_the_next_round_trip_ends(frame, env, keys):
    open_chat(frame, env)
    keys.on("reply_text")
    keys.go()
    row_of(frame, "Blocked one")
    keys.press(wx.WXK_RETURN)
    assert loaded(frame, "Blocked one") and frame._express_place is None
    keys.on("chat_list")
    keys.go()
    assert frame._express_open
    keys.go()
    assert frame._open.title == "Blocked one" and keys.window is frame.chat_list


@pytest.mark.parametrize("how", ["deleted", "deleted, not yet refreshed", "hidden"])
def test_a_chat_that_has_gone_goes_to_the_session_list_and_says_why(frame, env, keys, how):
    open_chat(frame, env)
    keys.on("reply_text")
    keys.go()
    info = frame._current_info("own:own-1")
    if how == "hidden":
        frame.hidden.hide(info.key)
    else:
        frame.store.remove("own-1")
    if how == "deleted":  # as a refresh finds it
        frame._snapshot.sessions[:] = [s for s in frame._snapshot.sessions if s.key != info.key]
    else:
        frame._leave_list(info)
        assert frame._current_info(info.key) is not None
    env["feedback"].clear()
    keys.on("chat_list")
    keys.go()
    assert keys.given == ["session_list"] and frame._open is None
    assert env["feedback"] == [
        "Hub probe is hidden now. To list it, check Hidden under Show in Filter Sessions." if how == "hidden" else
        "Hub probe isn't in the session list any more."]
    settle(frame)


def test_a_chat_out_of_the_view_archived_or_renamed_still_opens(frame, env, keys):
    open_chat(frame, env, "Quiet one")
    keys.on("desktop_note")
    keys.go()
    frame._set_session_search("Blocked")
    for i, info in enumerate(frame._snapshot.sessions):
        if info.title == "Quiet one":
            frame._snapshot.sessions[i] = dataclasses.replace(info, archived=True,
                                                              title="Quiet two")
    keys.on("chat_list")  # back from the filter's box
    keys.go()
    assert frame._open.title == "Quiet two" and keys.given == ["desktop_note"]
    assert loaded(frame, "Quiet two")


def test_a_chat_already_hidden_when_you_left_it_opens_again(frame, env, keys):
    open_chat(frame, env)
    frame.hidden.hide("own:own-1")
    keys.on("reply_text")
    keys.go()
    keys.go()
    assert frame._open.key == "own:own-1" and keys.given == ["reply_text"]


def test_a_chat_too_new_for_the_session_list_opens_again(frame, env, keys):
    replies(env)
    turn_on(frame)
    own = OwnSession("own-2", "Just made", "C:\\G\\Scratch", started=False)
    frame.store.add(own)
    frame.open_session(own.to_info())
    keys.on("reply_text")
    keys.go()
    assert frame._current_info("own:own-2") is None
    keys.go()
    assert frame._open.title == "Just made" and keys.given == ["reply_text"]


def test_a_chat_given_a_new_id_while_you_are_in_express(frame, env, keys, fake_runner):
    """Left with its turn running; Claude's first word is its real id."""
    open_chat(frame, env)
    frame.reply_text.SetValue("go")
    frame.on_send()
    frame.reply_text.SetValue("next")
    keys.on("reply_text")
    keys.go()
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("started", session_id="own-9"))
    keys.go()
    assert frame._open.key == "own:own-9" and "own-9" in frame._runners
    assert keys.given == ["reply_text"] and frame.reply_text.GetValue() == "next"
    frame._runners.clear()


@pytest.fixture
def slow(frame, monkeypatch):
    """Hub probe's messages don't load until ``release`` is set."""
    gate = threading.Event()
    real = frame.sessions.open_reader

    def open_reader(info):
        if info.title == "Hub probe":
            gate.wait(10)
        return real(info)
    yield lambda: monkeypatch.setattr(frame.sessions, "open_reader", open_reader), gate
    gate.set()


def test_a_slow_chat_lands_on_the_message_without_taking_the_focus(frame, env, keys, slow,
                                                                   monkeypatch):
    open_chat(frame, env)
    keys.on("chat_list")
    frame.chat_list.SetSelection(1)
    keys.go()
    hold, gate = slow
    hold()
    keys.go()
    assert not frame._chat_loaded and frame.chat_list.GetCount() == 0
    keys.on("session_list")  # moved on while it loads
    gate.set()
    assert loaded(frame, "Hub probe")
    assert keys.window is frame.session_list and not keys.given
    keys.on("chat_list")
    assert read_by_enter(frame, keys, monkeypatch) == ["Looking first."]


def test_a_chat_given_a_new_id_while_it_loads_again(frame, env, keys, slow, fake_runner,
                                                    monkeypatch):
    open_chat(frame, env)
    frame.reply_text.SetValue("go")
    frame.on_send()
    keys.on("chat_list")
    frame.chat_list.SetSelection(1)
    keys.go()
    hold, gate = slow
    hold()
    keys.go()
    add_transcript(env, "C:\\G\\Scratch", "own-9", CHAT)
    frame._on_turn_event({"id": "own-1"}, "Hub probe", TurnEvent("started", session_id="own-9"))
    gate.set()
    assert loaded(frame, "Hub probe") and frame._open.key == "own:own-9"
    assert read_by_enter(frame, keys, monkeypatch) == ["Looking first."]
    frame._runners.clear()


def test_another_chat_opened_while_it_loads_is_left_alone(frame, env, keys, slow, monkeypatch):
    open_chat(frame, env)
    keys.on("chat_list")
    frame.chat_list.SetSelection(0)
    keys.go()
    hold, gate = slow
    hold()
    keys.go()
    assert frame._land_on_load is not None
    frame.open_session(next(s for s in frame._snapshot.sessions if s.title == "Quiet one"))
    assert frame._land_on_load is None
    gate.set()
    assert loaded(frame, "Quiet one")
    assert frame._open.title == "Quiet one"
    assert read_by_enter(frame, keys, monkeypatch) == ["Thanks"]


@pytest.mark.parametrize("presses", [2, 3, 6, 7])
def test_pressed_quickly_it_still_knows_the_message(frame, env, keys, slow, monkeypatch, presses):
    open_chat(frame, env)
    keys.on("chat_list")
    frame.chat_list.SetSelection(1)
    hold, gate = slow
    hold()
    for _ in range(presses):
        keys.go()
    assert frame._express_open == bool(presses % 2)
    if presses % 2:
        keys.go()
    gate.set()
    assert loaded(frame, "Hub probe")
    assert read_by_enter(frame, keys, monkeypatch) == ["Looking first."]


def test_left_while_it_loads_it_opens_on_the_newest(frame, env, keys, slow, monkeypatch):
    replies(env)
    add_transcript(env, "C:\\G\\Scratch", "own-1", CHAT)
    turn_on(frame)
    hold, gate = slow
    hold()
    select(frame, "Hub probe")
    frame.on_open_session()
    keys.on("chat_list")
    keys.go()
    assert frame._express_open and frame.chat_list.GetCount() == 3
    keys.go()
    gate.set()
    assert loaded(frame, "Hub probe")
    assert read_by_enter(frame, keys, monkeypatch) == ["Nothing more."]


def test_a_message_waiting_for_the_chat_to_get_ready_is_in_its_reply_box(frame, env, keys,
                                                                         monkeypatch):
    """As when you open another chat; and it's there when you come back."""
    from types import SimpleNamespace
    from thechatplace.transcript import ASSISTANT, ChatMessage, Transcript
    replies(env)
    turn_on(frame)
    frame.store.add(OwnSession("cx-1", "Codex one", "C:\\G\\Scratch", provider="codex",
                               started=True))
    info = frame.store.get("cx-1", provider="codex").to_info()
    reader = SimpleNamespace(refresh=lambda: True, transcript=Transcript(
        messages=[ChatMessage(ASSISTANT, "Ready soon", key="c1")]))
    monkeypatch.setattr(frame.sessions, "open_reader", lambda i: reader)
    monkeypatch.setattr(frame.sessions, "owned_action", lambda *a, **k: False)
    monkeypatch.setattr(frame, "_can_edit", lambda i: True)
    monkeypatch.setattr(frame, "_prepare_runtime_chat", lambda i: None)
    frame.open_session(info)
    frame._relay_waiting[info.key] = "Forwarded words"
    frame.reply_text.SetValue("Half typed")
    keys.on("reply_text")
    env["feedback"].clear()
    keys.go()
    assert info.key not in frame._relay_waiting
    assert env["feedback"] == ["The message for Codex one wasn't sent. It's in that chat's "
                               "reply box."]
    keys.go()
    assert frame._open.key == info.key and keys.given == ["reply_text"]
    assert frame.reply_text.GetValue() == "Forwarded words\n\nHalf typed"
    frame._codex_preparing.clear()
    frame._codex_drafts.clear()


def test_a_dialog_open_or_the_window_closing_it_does_nothing(frame, env, keys, monkeypatch):
    open_chat(frame, env)
    keys.on("reply_text")
    with monkeypatch.context() as patched:
        patched.setattr(frame, "_modal_open", lambda: True)
        keys.go()
        assert frame._open is not None and not keys.given
    with monkeypatch.context() as patched:
        patched.setattr(frame, "_closing", True)
        frame.go_to_express()
        assert frame._open is not None and not keys.given
    keys.go()
    assert frame._express_open


def test_turned_off_or_a_chat_opened_by_itself_forgets_the_place(frame, env, keys):
    open_chat(frame, env)
    keys.on("reply_text")
    keys.go()
    frame._express_set(False, say=False)
    assert frame._express_place is None
    env["feedback"].clear()
    keys.on("chat_list")
    keys.go()
    assert env["feedback"] == ["Express is off. View, Express turns it on."]
    frame._express_set(True, say=False)
    settle(frame)
    select(frame, "Hub probe")
    frame.on_open_session()
    keys.on("reply_text")
    keys.go()
    # A new Codex or Copilot chat made in the background opens in its place.
    frame.open_session(next(s for s in frame._snapshot.sessions if s.title == "Quiet one"))
    assert frame._express_place is None
    keys.on("desktop_note")
    keys.go()
    keys.go()
    assert frame._open.title == "Quiet one" and keys.given == ["desktop_note"]


def test_rows_that_cant_be_written_leave_no_chat_to_act_on_and_a_way_back(frame, env, keys,
                                                                          monkeypatch):
    """No chat is open by then: you aren't left in its reply box, no command
    means a row, the next refresh writes them, and the key still goes back."""
    open_chat(frame, env)
    frame.reply_text.SetValue("Half typed")
    keys.on("reply_text")

    def fails(*args):
        raise RuntimeError("half written")
    with monkeypatch.context() as patched:
        patched.setattr(frame.chat_rows, "switch", fails)
        with pytest.raises(RuntimeError):
            frame.go_to_express()
    assert keys.given == ["chat_list"] and not frame.own_reply.IsShown()
    assert frame._express_selected() is None
    frame._express_fill()
    assert len(frame._express_keys) == 3 and frame._express_selected() is not None
    assert frame.chat_rows.state.label == "Messages in Express"
    keys.go()
    assert keys.given == ["reply_text"] and frame.reply_text.GetValue() == "Half typed"


def test_a_control_that_has_gone_gives_the_nearest(frame, env, keys):
    open_chat(frame, env)
    frame._attachments["own-1"] = [str(env["tmp"] / "notes.txt")]
    frame._show_attachments()
    keys.on("attach_list")
    keys.go()
    frame._attachments.clear()
    keys.go()
    assert keys.given == ["reply_text"]


def test_with_the_focus_in_nothing_it_goes_to_express_and_keeps_the_place(frame, env, keys):
    open_chat(frame, env)
    keys.on("reply_text")
    keys.go()
    keys.window = None
    keys.go()
    assert keys.given == ["chat_list"] and frame._express_open
    keys.go()
    assert frame._open.title == "Hub probe" and keys.given == ["reply_text"]
