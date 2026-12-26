"""Express (#737) in the window: the pinned row, the list, its keys and R.
These tests construct windows: run them in the VM or CI only."""
import dataclasses
import sys
from types import SimpleNamespace

import pytest

wx = pytest.importorskip("wx")

from test_ui_hidden import (_moved, env, fake_runner, frame, holds_rows,  # noqa: F401,E402
                            select, settle, tab_order)
from fake_env import add_transcript, pump, status_field  # noqa: E402
from records import assistant_block, text_block, user_text  # noqa: E402
from thechatplace import express as express_text  # noqa: E402
from thechatplace import session_filter as sf  # noqa: E402
from thechatplace.express import EXPRESS_KEY  # noqa: E402
from thechatplace.sessions import SORT_VALUES, sort_sessions  # noqa: E402
from thechatplace.ui import express as express_ui  # noqa: E402
from thechatplace.ui.dialogs import ExpressReplyDialog  # noqa: E402


def replies(env):
    """Something in each of the fixture's three chats: a reply, and for the
    quiet one a message of yours after it (Express shows the reply)."""
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Tidy it"),
                                                 assistant_block(text_block("Tidied."), "a1"),
                                                 user_text("Thanks")])
    add_transcript(env, "C:\\G\\Repo", "cli-b", [user_text("Name it"),
                                                 assistant_block(text_block("Which name?"), "b1")])
    add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("Probe it"),
                                                    assistant_block(text_block("Probed."), "o1")])


def turn_on(frame):
    frame._express_set(True, say=False)
    settle(frame)
    assert pump(lambda: frame._list_keys[:1] == [EXPRESS_KEY])


def open_express(frame):
    frame.session_list.SetSelection(0)
    frame.on_open_session()
    assert frame._express_open


def row_of(frame, title):
    for i, key in enumerate(frame._express_keys):
        if frame._express_rows[key].title == title:
            frame.chat_list.SetSelection(i)
            return i
    raise AssertionError(f"{title} not in Express")


class Dialog:
    """ExpressReplyDialog, answered: sends ``text`` once, as Send would."""
    text = "Ship it"
    seen = []

    def __init__(self, parent, title, send, say=None, text=""):
        Dialog.seen.append(title)
        self.result = send(Dialog.text)

    def ShowModal(self):
        return wx.ID_OK if self.result else wx.ID_CANCEL

    def Destroy(self):
        pass


@pytest.fixture
def dialog(monkeypatch):
    Dialog.seen, Dialog.text = [], "Ship it"
    monkeypatch.setattr(express_ui, "ExpressReplyDialog", Dialog)
    return Dialog


def test_off_by_default(frame):
    assert not frame.speech.express_enabled
    assert EXPRESS_KEY not in frame._list_keys and frame.session_list.GetCount() == 3
    assert not frame.menu_items["express_toggle"].IsChecked()


@pytest.mark.parametrize("move", [False, True])
def test_express_menu_hides_only_its_original_chat(frame, env, focus, move, monkeypatch):
    """The chat the menu opened on, though you're on another by the time its
    command runs (#826)."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    frame.chat_list.SetFocus()
    row_of(frame, "Quiet one")
    key = frame._express_selected().key

    def choose(menu, position):
        assert frame._popups_open == 1
        item = next(i for i in menu.GetMenuItems() if i.GetItemLabelText() == "Hide Session")
        if move:
            frame.chat_list.SetSelection((frame.chat_list.GetSelection() + 1)
                                         % frame.chat_list.GetCount())
        return item.GetId()

    called = []
    hide = frame.on_hide

    def on_hide():
        called.append(frame._popups_open)
        hide()

    monkeypatch.setattr(frame, "on_hide", on_hide)
    monkeypatch.setattr(frame.chat_list, "GetPopupMenuSelectionFromUser", choose)
    monkeypatch.setattr(frame.chat_list, "PopupMenu", lambda *args: pytest.fail("bound popup"))
    frame._on_message_menu()
    assert key in frame.hidden and len(frame.hidden.keys()) == 1
    assert called == [0]


@pytest.mark.parametrize("index", [0, 1, 2])
def test_hidden_row_leaves_express_immediately(frame, env, focus, monkeypatch, index):
    replies(env)
    turn_on(frame)
    open_express(frame)
    frame.chat_list.SetFocus()
    keys = list(frame._express_keys)
    frame.chat_list.SetSelection(index)
    monkeypatch.setattr(frame, "refresh_sessions", lambda *a, **kw: None)
    frame.on_hide()
    keys.pop(index)
    assert frame._express_keys == keys
    assert frame._express_selected().key == keys[min(index, len(keys) - 1)]
    assert wx.Window.FindFocus() is frame.chat_list


@pytest.mark.parametrize("where", ["express", "session_list", "session_list_express_open"])
def test_hid_says_where_to_bring_it_back(frame, env, focus, monkeypatch, where):
    """In Express the chat's own menu has Bring Back Session; in the session
    list, the Session menu (#979)."""
    replies(env)
    turn_on(frame)
    monkeypatch.setattr(frame, "refresh_sessions", lambda *a, **kw: None)
    if where == "express":
        open_express(frame)
        frame.chat_list.SetFocus()
        title = frame._express_selected().title
    else:
        if where == "session_list_express_open":
            open_express(frame)
        frame.session_list.SetFocus()
        select(frame, "Quiet one")
        title = "Quiet one"
    env["feedback"].clear()
    frame.on_hide()
    said = [t for t in env["feedback"] if t.startswith("Hid ")]
    assert len(said) == 1 and said[0].startswith(f"Hid {title}.")
    if where == "express":
        assert said[0].endswith("then choose Bring Back Session from its menu in Express.")
    else:
        assert said[0].endswith("then choose Session, Bring Back Session.")


def test_last_hidden_chat_leaves_the_empty_line(frame, env, focus, monkeypatch):
    replies(env)
    turn_on(frame)
    frame._set_session_search("Quiet")
    open_express(frame)
    frame.chat_list.SetFocus()
    monkeypatch.setattr(frame, "refresh_sessions", lambda *a, **kw: None)
    frame.on_hide()
    assert frame._express_keys == []
    assert list(frame.chat_list.GetStrings()) == [express_text.EMPTY_LINE]
    assert wx.Window.FindFocus() is frame.chat_list
    monkeypatch.setattr(frame.chat_list, "GetPopupMenuSelectionFromUser",
                        lambda *args: pytest.fail("empty popup"))
    frame._on_message_menu()
    assert env["feedback"][-1] == "No chat selected."


@pytest.mark.parametrize("answer", [wx.NO, wx.YES])
def test_express_confirm_delete_restores_focus(frame, env, focus, monkeypatch, answer):
    replies(env)
    turn_on(frame)
    open_express(frame)
    frame.chat_list.SetFocus()
    keys = list(frame._express_keys)
    index = keys.index("own:own-1")
    frame.chat_list.SetSelection(index)
    def confirm(text, title, style, parent):
        assert style & wx.NO_DEFAULT
        focus["window"] = None
        return answer
    monkeypatch.setattr(wx, "MessageBox", confirm)
    monkeypatch.setattr(frame, "refresh_sessions", lambda *a, **kw: None)
    frame._express_delete()
    if answer == wx.YES:
        keys.pop(index)
    assert keys == frame._express_keys
    assert frame._express_selected().key == keys[min(index, len(keys) - 1)]
    assert wx.Window.FindFocus() is frame.chat_list


@pytest.mark.parametrize("source,provider,hidden,can_delete", [
    ("own", "claude", False, True), ("desktop", "claude", False, False),
    ("terminal", "claude", False, False), ("agents", "agents", False, True),
    ("imported", "imported", False, True), ("kept", "claude", False, True),
    ("own", "claude", True, True)])
def test_express_menu_commands_and_access_keys(frame, monkeypatch, source, provider,
                                               hidden, can_delete):
    from dataclasses import replace
    info = replace(frame._snapshot.sessions[0], source=source, provider=provider)
    if hidden:
        frame.hidden.hide(info.key)
    handlers = {"Open Chat": "express_open_chat", "Read Latest Reply": "express_read_reply",
                "Reply...": "express_reply", "Copy Latest Reply": "_express_copy",
                "Properties...": "on_properties", "Favorite": "on_favorite"}
    if hidden:
        handlers["Bring Back Session"] = "on_unhide"
    else:
        handlers["Hide Session"] = "on_hide"
    if can_delete:
        handlers["Delete Session Permanently..."] = "_express_delete"
    called = []
    for handler in handlers.values():
        monkeypatch.setattr(frame, handler, lambda h=handler: called.append(h))
    menu, actions = frame._express_menu(info)
    try:
        items = [i for i in menu.GetMenuItems() if not i.IsSeparator()]
        assert {i.GetItemLabelText() for i in items} == set(handlers)
        letters = [i.GetItemLabel().split("&")[1][0].lower() for i in items]
        assert len(letters) == len(set(letters))
        for item in items:
            actions[item.GetId()]()
            assert called.pop() == handlers[item.GetItemLabelText()]
    finally:
        menu.Destroy()


@pytest.mark.parametrize("ctrl,alt,shift", [
    (False, False, False), (False, False, True), (True, False, False),
    (True, False, True), (False, True, False), (False, True, True)])
def test_express_delete_shortcuts(frame, monkeypatch, ctrl, alt, shift):
    called = []
    monkeypatch.setattr(frame, "on_hide", lambda: called.append("hide"))
    monkeypatch.setattr(frame, "_express_delete", lambda: called.append("delete"))
    event = SimpleNamespace(ShiftDown=lambda: shift, AltDown=lambda: alt)
    assert frame._express_key(event, wx.WXK_DELETE, ctrl) == (not ctrl and not alt)
    assert called == ([] if ctrl or alt else ["delete" if shift else "hide"])


def test_on_it_is_the_first_row_under_every_sort_and_filter(frame, env):
    replies(env)
    turn_on(frame)
    assert frame.menu_items["express_toggle"].IsChecked()
    assert frame.session_list.GetCount() == 4
    assert frame.session_list.GetString(0).startswith("Express, 3 chats")
    for order in SORT_VALUES:
        frame.on_sort(order)
        settle(frame)
        assert frame._list_keys[0] == EXPRESS_KEY
    frame._set_session_search("Quiet")
    assert frame._list_keys[0] == EXPRESS_KEY
    assert frame.session_list.GetString(0) == "Express, 1 chat"
    assert frame.session_list.GetCount() == 2
    frame._set_session_search("")
    frame._express_set(False, say=False)
    assert EXPRESS_KEY not in frame._list_keys


def test_the_express_row_is_never_a_chat(frame, env):
    turn_on(frame)
    frame.session_list.SetSelection(0)
    assert frame._current_info(EXPRESS_KEY) is None
    assert frame._selected_session() is None
    for handler in (frame.on_rename, frame.on_hide, frame.on_delete_permanently,
                    frame.on_export):
        env["feedback"].clear()
        handler()
        assert env["feedback"] and "selected" in env["feedback"][-1].lower(), handler
    assert frame._list_keys[0] == EXPRESS_KEY  # nothing hid or deleted it


def test_enter_opens_the_list_on_its_first_chat(frame, env):
    from thechatplace.sessions import SORT_STATUS, sort_sessions
    replies(env)
    turn_on(frame)
    open_express(frame)
    assert frame.chat_list.GetCount() == 3 and frame.chat_list.GetSelection() == 0
    # In the session list's order (#848), here by status: needs you first,
    # then working, then the rest.
    rows = [frame._express_rows[k] for k in frame._express_keys]
    assert [r.key for r in rows] == [r.key for r in sort_sessions(rows, SORT_STATUS)]
    quiet = frame._express_rows[next(k for k in frame._express_keys
                                     if frame._express_rows[k].title == "Quiet one")]
    assert quiet.last_reply == "Tidied."  # the reply, not "Thanks"
    # The row says what the chat is doing and its newest line, as the
    # session list's Last message column does: here your "Thanks".
    line = frame.chat_list.GetString(frame._express_keys.index(quiet.key))
    assert line.startswith(f"Quiet one, Claude, {quiet.field_values()['status']}, You: Thanks")
    assert not frame.own_reply.IsShown() and not frame.desktop_reply.IsShown()
    assert frame.express_note_panel.IsShown()
    assert callable(frame.express_reply)  # R's handler, never hidden by a control's name
    assert frame.express_note.GetValue() == "Press R to reply to the chat you're on."
    # Alt+M still reaches the list (it's "Messages in ...", as a chat's is).
    # Only the label: how many is in the status bar, not the list's name (#870).
    assert frame.messages_label.GetLabel() == "&Messages in Express:"
    assert frame.chat_list.GetName() == "Messages in Express"
    assert status_field(frame.GetStatusBar(), 1) == "Express, 3 chats"
    assert frame._open is None


def test_answer_with_nothing_waiting_says_r_replies_in_express(frame, env):
    """Express has no reply box: an answer in words goes with R on the
    chat's row (#814)."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    frame.on_answer()
    said = env["feedback"][-1]
    assert said == ("No session is waiting for an answer. If a chat asked you something in its "
                    "reply, press R on its row to reply.")
    # Leaving Express for a chat brings the reply box, and its words, back.
    select(frame, "Hub probe")
    frame.on_open_session()
    frame.on_answer()
    assert "type your answer in the reply box" in env["feedback"][-1]


def test_sort_express_reorders_on_the_same_chat_and_is_kept(frame, env):
    replies(env)
    turn_on(frame)
    open_express(frame)
    frame.chat_list.SetFocus()
    row_of(frame, "Quiet one")
    items = frame.express_sort_items
    # Every order Sort Sessions has, after the session list's own (#848),
    # which it starts on.
    assert list(items) == express_text.ORDER_VALUES
    assert items[express_text.ORDER_LIST].IsChecked()
    env["feedback"].clear()
    frame.on_sort_express("title")
    titles = [frame._express_rows[k].title for k in frame._express_keys]
    assert titles == sorted(titles, key=str.casefold)
    assert frame._express_rows[frame._express_keys[frame.chat_list.GetSelection()]].title == "Quiet one"
    assert items["title"].IsChecked()
    assert env["feedback"][-1] == "Express sorted by title."
    assert frame.speech.express_order == "title"
    frame.on_sort_express("title")
    assert env["feedback"][-1] == "Express is already sorted by title."
    # Newest first in Express, whatever the session list's order; the
    # session list's own order is untouched by it.
    before = list(frame._list_keys)
    frame.on_sort_express("newest")
    times = [frame._express_rows[k].last_activity_ms for k in frame._express_keys]
    assert times == sorted(times, reverse=True)
    assert env["feedback"][-1] == "Express sorted newest first."
    frame.on_sort_express(express_text.ORDER_LIST)
    settle(frame)
    assert frame._list_keys == before
    # Back in the session list's order.
    rows = [frame._express_rows[k] for k in frame._express_keys]
    assert [r.key for r in rows] == [r.key for r in sort_sessions(rows, frame.speech.session_order)]


def test_a_resort_sets_every_row_then_selects_yours_once(frame, env, monkeypatch):
    """#853: rewriting the rows one at a time with yours selected left JAWS
    reading the chat that used to be on your new row. As a native list
    re-sorted in place, and the messages list for its columns (#846): every
    row set at once, then yours selected on its new row, once."""
    from thechatplace.platform_paths import list_box_caret
    replies(env)
    turn_on(frame)
    open_express(frame)
    frame.chat_list.SetFocus()
    frame.on_sort_express("newest")
    row_of(frame, "Quiet one")
    quiet = frame._express_keys[frame.chat_list.GetSelection()]
    before = list(frame._express_keys)
    calls = []
    listbox = frame.chat_list
    for name in ("Set", "SetString", "SetSelection"):
        real = getattr(listbox, name)
        monkeypatch.setattr(listbox, name,
                            lambda *a, _n=name, _r=real: (calls.append(_n), _r(*a))[1])
    frame.on_sort_express("oldest")
    assert frame._express_keys != before and set(frame._express_keys) == set(before)
    mine = frame._express_keys.index(quiet)
    # On Linux GTK's cursor, put on it, selects it.
    assert calls == ["Set", "SetSelection"][:1 if wx.Platform == "__WXGTK__" else 2]
    assert listbox.GetSelection() == mine
    assert list_box_caret(listbox.GetHandle()) in (None, mine)


def test_sort_sessions_resorts_an_express_that_follows_it(frame, env):
    """With Sort Express on Same as the Session List (#848), choosing another
    order in Sort Sessions puts Express in it at once, on the same chat, even
    with you in Express's list, where a refresh holds the order still. An
    Express with an order of its own stays as it is."""
    from thechatplace.sessions import SORT_OLDEST
    replies(env)
    turn_on(frame)
    open_express(frame)
    frame.chat_list.SetFocus()
    row_of(frame, "Quiet one")
    frame.on_sort(SORT_OLDEST)
    times = [frame._express_rows[k].last_activity_ms for k in frame._express_keys]
    assert times == sorted(times)
    assert frame._express_rows[frame._express_keys[frame.chat_list.GetSelection()]].title == "Quiet one"
    frame.on_sort_express("title")
    by_title = list(frame._express_keys)
    frame.on_sort("newest")
    assert frame._express_keys == by_title


def _set_chat(frame, title, **changes):
    """The snapshot's chat named ``title`` changed in place, as a refresh would."""
    import dataclasses
    sessions = frame._snapshot.sessions
    i = next(i for i, s in enumerate(sessions) if s.title == title)
    sessions[i] = dataclasses.replace(sessions[i], **changes)
    return sessions[i]


@holds_rows
def test_the_row_you_are_on_holds_while_its_chat_works(frame, env, focus):
    """While its chat works, the row you're on isn't rewritten for each new
    line (it would be read again at every step); it is when its status
    changes, and as soon as you leave it. Other rows change at once."""
    from thechatplace.sessions import IDLE, WORKING
    replies(env)
    turn_on(frame)
    open_express(frame)
    frame.chat_list.SetFocus()
    _set_chat(frame, "Quiet one", state=WORKING, last_message="Claude: Step one")
    frame._express_fill(frozen=True)
    on = row_of(frame, "Quiet one")
    shown = frame.chat_list.GetString(on)
    assert "Step one" in shown
    _set_chat(frame, "Quiet one", last_message="Claude: Step two", last_reply="Step two")
    other = _set_chat(frame, "Blocked one", last_message="Claude: Moved on")
    frame._express_fill(frozen=True)
    assert frame.chat_list.GetString(on) == shown  # held
    assert "Moved on" in frame.chat_list.GetString(frame._express_keys.index(other.key))
    # Leaving it writes it as it is now.
    away = (on + 1) % frame.chat_list.GetCount()
    frame.chat_list.SetSelection(away)
    _moved(frame.chat_list)
    # Once the list has finished moving (wx.CallAfter).
    assert pump(lambda: "Step two" in frame.chat_list.GetString(on))
    assert frame.chat_list.GetSelection() == away
    # Back on it, a status change writes it at once.
    frame.chat_list.SetSelection(on)
    _moved(frame.chat_list)
    settle(frame)
    _set_chat(frame, "Quiet one", state=IDLE, last_message="Claude: All done")
    frame._express_fill(frozen=True)
    assert "All done" in frame.chat_list.GetString(on) and "idle" in frame.chat_list.GetString(on)


def test_sorting_keeps_you_on_a_chat_no_longer_one_of_the_newest(frame, env):
    replies(env)
    turn_on(frame)
    open_express(frame)
    frame.chat_list.SetFocus()
    on = min(frame._express_rows.values(), key=lambda r: r.last_activity_ms)
    row_of(frame, on.title)
    frame.speech.express_count = 1
    frame._express_fill(frozen=True)  # kept, frozen, though not the newest one
    assert on.key in frame._express_keys
    frame.on_sort_express("title")
    assert on.key in frame._express_keys
    assert frame._express_keys[frame.chat_list.GetSelection()] == on.key


def test_commands_in_express_act_on_the_row_you_are_on(frame, env):
    """F2, Properties, Export and the rest mean the Express row's chat, not
    whatever the session list has highlighted."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    frame.session_list.SetSelection(frame._list_keys.index(
        next(k for k in frame._list_keys if k != EXPRESS_KEY)))
    row_of(frame, "Blocked one")
    frame.chat_list.SetFocus()
    assert frame._selected_session().title == "Blocked one"


def test_the_note_on_replying_is_one_line_named_and_go_to_reply_box_lands_on_it(frame, env,
                                                                                monkeypatch):
    """Where the reply box would be: a one-line read-only box, sized to what
    it says (it was a box of several lines holding one), named for screen
    readers, and where Go to Reply Box (F6's reply stop) lands."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    note = frame.express_note
    # Multi-line, as a read-only one-line box isn't a Tab stop on Windows.
    assert note.IsMultiLine() and not note.IsEditable()
    assert note.GetName() == "About replying"
    # One line high: no taller than the reply box's one-line neighbours.
    assert note.GetSize().height < frame.FromDIP(60)
    # The messages list has the room the reply area had.
    assert frame.chat_list.GetSize().height > frame.express_note_panel.GetSize().height * 4
    focused = []
    monkeypatch.setattr(note, "SetFocus", lambda: focused.append(note))
    frame.focus_reply()
    assert focused == [note]
    assert frame.PANE_REPLY in frame._panes()  # F6 stops there too
    # Opening a chat puts the reply area back, and the note goes.
    row_of(frame, "Hub probe")
    frame.express_open_chat()
    assert not frame.express_note_panel.IsShown() and frame.own_reply.IsShown()


def test_tab_goes_from_the_list_to_the_note_then_on(frame, env):
    """The Tab order as the window walks it (AcceptsFocusFromKeyboard), not
    SetFocus: the note was skipped by real Tab presses in the VM, because a
    read-only one-line box isn't a Tab stop on Windows."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    assert tab_order(frame) == [frame.session_list, frame.chat_list, frame.express_note,
                                frame.activity_check, frame.new_btn, frame.refresh_btn]


@holds_rows
def test_a_held_message_row_never_reaches_express(frame, env, monkeypatch):
    """#799: the list is shared. A chat's message row held while its reply
    grows is forgotten as Express opens, with the write still owed for it, and
    Express's rows are written by Express alone, never from the chat's words."""
    from test_ui_hidden import _held_row
    replies(env)  # so Express has chats to list
    turn_on(frame)
    _held_row(frame, env, monkeypatch)
    _moved(frame.chat_list)  # its write is on its way
    open_express(frame)
    rows = list(frame.chat_list.GetStrings())
    assert frame.chat_rows.held is None and frame._open is None
    assert not any("And more." in row and row.startswith("Claude:") for row in rows)
    used = []
    for name in ("lines", "row"):
        monkeypatch.setattr(frame._message_rows, name, lambda *a, _name=name, **k: used.append(_name))
    wx.Yield()
    frame._write_finished_row()
    frame._express_fill()
    frame._rebuild_chat_list()  # a turn's event for a chat that isn't loaded
    _moved(frame.chat_list)
    wx.Yield()
    assert used == [] and frame.chat_rows.held is None
    assert frame.chat_list.GetCount() == len(rows) == len(frame._express_keys) == 3


def test_enter_on_a_row_opens_that_chat(frame, env):
    replies(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Blocked one")
    frame.express_open_chat()
    assert not frame._express_open and frame._open.title == "Blocked one"


def test_a_chat_opened_from_express_names_the_list_at_once(frame, env, monkeypatch):
    """bld02: JAWS heard "Messages in Express" while a chat opened from it
    loaded, with focus in the list, when the chat opened was the one open
    before Express. It's named as soon as it opens."""
    replies(env)
    select(frame, "Blocked one")
    frame.on_open_session()
    settle(frame)
    turn_on(frame)
    open_express(frame)
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    monkeypatch.setattr(frame.chat_list, "HasFocus", lambda: True)
    row_of(frame, "Blocked one")
    frame.express_open_chat()
    assert "Express" not in frame.messages_label.GetLabel()
    assert frame.messages_label.GetLabel() == "&Messages in Blocked one:"
    assert frame.chat_list.GetName() == "Messages in Blocked one"


def test_escape_goes_back_to_the_express_row_and_enter_comes_back(frame, env):
    replies(env)
    turn_on(frame)
    open_express(frame)
    frame.session_list.SetSelection(2)
    frame._express_back_to_list()
    assert frame.session_list.GetSelection() == 0
    assert frame._express_open  # still shown, as a chat stays loaded
    frame.on_open_session()
    assert env["feedback"][-1] == "Back in Express, 3 chats."


def test_r_on_an_own_claude_chat_sends_without_leaving_express(frame, env, fake_runner, dialog):
    replies(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Hub probe")
    frame.express_reply()
    assert dialog.seen == ["Reply to Hub probe (Claude)"]
    assert fake_runner.instances and fake_runner.instances[-1].prompt == "Ship it"
    assert frame._express_open and frame._open is None
    assert frame._express_rows[frame._express_keys[frame.chat_list.GetSelection()]].title \
        == "Hub probe"


def test_r_on_a_desktop_chat_says_why_and_offers_continue_here(frame, env, dialog, monkeypatch):
    replies(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Quiet one")
    from thechatplace.ui.dialogs import ContinueHereQuestionDialog
    asked = []
    real = ContinueHereQuestionDialog

    class Question(real):
        def ShowModal(self):
            # The app's own dialog (bld02): Cancel the default and focused,
            # and Escape is Cancel, on every platform.
            asked.append((self.GetTitle(), self.question.GetLabel(),
                          self.GetDefaultItem() is self.cancel, self.GetEscapeId(),
                          self.continue_here.GetLabel()))
            return wx.ID_CANCEL
    continued = []
    monkeypatch.setattr(frame, "on_continue_here", lambda source=None: continued.append(source))
    monkeypatch.setattr(express_ui, "ContinueHereQuestionDialog", Question)
    frame.express_reply()
    assert dialog.seen == []  # no reply box for it
    title, text, cancel_default, escape, continue_label = asked[0]
    assert title == "Reply to Quiet one (Claude)"
    assert "desktop" in text.lower() and "Continue it here" in text
    assert cancel_default and escape == wx.ID_CANCEL
    assert continue_label == "&Continue Here..."
    assert continued == [] and frame._express_open


def test_a_failed_send_keeps_the_text(frame, env, dialog, monkeypatch):
    from thechatplace import platform_paths
    replies(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Hub probe")
    boxes = []
    monkeypatch.setattr(platform_paths, "find_claude",
                        lambda: platform_paths.ClaudeLookup(None, "Claude Code isn't installed."))
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: boxes.append(text))
    sent = []
    real = frame._express_send
    monkeypatch.setattr(frame, "_express_send",
                        lambda key, text, where=None: sent.append(real(key, text, where))
                        or sent[-1])
    frame.express_reply()
    # The send said why and returned False: the dialog keeps the text.
    assert sent == [False] and boxes
    assert frame._express_open


def newest_first(frame):
    """Express in the session list's order, newest first: these tests are
    about the order holding, not about which order it is."""
    from thechatplace.sessions import SORT_NEWEST
    frame.speech.express_order = express_text.ORDER_LIST
    frame.speech.session_order = SORT_NEWEST


def test_the_order_holds_while_you_are_in_the_list(frame, env):
    replies(env)
    newest_first(frame)
    turn_on(frame)
    open_express(frame)
    before = list(frame._express_keys)
    last = frame._express_rows[before[-1]]
    for info in frame._snapshot.sessions:
        if info.key == last.key:
            info.last_activity_ms += 10_000_000  # now the newest
    frame._express_fill(frozen=True)
    assert frame._express_keys == before
    frame._express_fill(frozen=False)
    assert frame._express_keys[0] == last.key


def test_a_chat_finishing_while_you_are_in_the_list_doesnt_move_your_row(frame, env,
                                                                          monkeypatch):
    """The order is frozen while the list has focus, through the window's own
    refresh, when a chat works and finishes: its row says the new reply where
    it is, the row you're on stays yours, and coming back puts it in order."""
    import json
    from fake_env import add_desktop
    from thechatplace import hub
    replies(env)
    newest_first(frame)
    turn_on(frame)
    open_express(frame)
    before = list(frame._express_keys)
    quiet = next(k for k in before if frame._express_rows[k].title == "Quiet one")
    assert before[0] != quiet  # not the newest yet
    on = row_of(frame, "Blocked one")
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.chat_list))
    original = hub.load_live_status
    monkeypatch.setattr(hub, "load_live_status",
                        lambda directory=None, alive=None, started=None: original(
                            directory, alive=lambda pid: True, started=lambda pid: None))
    live = env["live"] / "4242.json"
    # Quiet one starts a turn, then finishes it, newer than every other chat.
    live.write_text(json.dumps({"pid": 4242, "sessionId": "cli-a", "status": "busy"}))
    frame.refresh_sessions()
    settle(frame)
    add_desktop(env, "local_a", "cli-a", "Quiet one", ago=-60_000)
    add_transcript(env, "C:\\G\\Repo", "cli-a", [user_text("Tidy it"),
                                                 assistant_block(text_block("Tidied."), "a1"),
                                                 user_text("And the rest"),
                                                 assistant_block(text_block("All tidy now."), "a2")])
    live.unlink()
    frame.refresh_sessions()
    settle(frame)
    assert pump(lambda: frame._express_rows[quiet].last_reply == "All tidy now.")
    newest = max(frame._snapshot.sessions, key=lambda s: s.last_activity_ms)
    assert newest.key == quiet
    assert frame._express_keys == before  # frozen while you're in the list
    assert frame.chat_list.GetSelection() == on  # still on Blocked one
    assert "All tidy now." in frame.chat_list.GetString(before.index(quiet))
    # Escape, then Enter on the Express row: in order again, newest first.
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    frame._express_back_to_list()
    frame.on_open_session()
    assert frame._express_keys[0] == quiet
    assert frame.chat_list.GetSelection() == 0


def test_turning_it_off_while_open_empties_the_messages(frame, env):
    replies(env)
    turn_on(frame)
    open_express(frame)
    frame._express_set(False, say=False)
    assert not frame._express_open
    assert frame.chat_list.GetString(0).startswith("No session loaded")
    assert EXPRESS_KEY not in frame._list_keys


def test_a_rows_text_is_as_much_of_the_reply_as_a_screen_reader_reads(frame, env):
    """#816: the row says what its name does, as a message's row does (#799),
    not a line cut short with more of the reply in its name."""
    long = " ".join(["word"] * 300)
    add_transcript(env, "C:\\G\\Scratch", "own-1", [assistant_block(text_block(long), "o1")])
    turn_on(frame)
    open_express(frame)
    index = row_of(frame, "Hub probe")
    assert long[:900] in frame.chat_list.GetString(index)
    assert frame.chat_rows.rows[index].text == frame.chat_list.GetString(index)
    # Settings reading first lines only: every row cut short at once, the one
    # you're on too, which would otherwise be held as it was.
    import copy
    before = frame.speech
    frame.speech = copy.copy(before)
    frame.speech.full_messages_in_list = False
    frame._express_settings_changed(before)
    assert long[:900] not in frame.chat_list.GetString(index)
    assert frame.chat_list.GetSelection() == index


def test_shift_enter_reads_the_whole_reply(frame, env, monkeypatch):
    replies(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Blocked one")
    read = []
    monkeypatch.setattr(frame, "_read_whole_message", lambda message, cwd=None: read.append(message))
    frame.express_read_reply()
    assert pump(lambda: read)
    assert read[0].text == "Which name?" and read[0].label == "Latest reply in Blocked one"


def _lists_shown(frame, monkeypatch, act=lambda dialog: None):
    """Lists, shown modally by looking at it, then doing ``act(dialog)``."""
    seen = []

    def show(dialog):
        page = dialog.current()
        seen.append(dict(title=dialog.GetTitle(), category=dialog.category, scope=dialog.scope,
                         rows=list(page.list.GetStrings()),
                         can_change_scope=dialog.scope_choice.IsEnabled()))
        act(dialog)
        return wx.ID_CANCEL
    monkeypatch.setattr(frame, "_show_lists", show)
    return seen


def _reply_with_links(env):
    replies(env)
    add_transcript(env, "C:\\G\\Repo", "cli-b", [
        user_text("See https://example.com/mine"),
        assistant_block(text_block("Look at [the notes](https://example.com/notes).\n\n"
                                   "```\npip list\n```"), "b1")])


def test_links_and_code_in_express_are_the_latest_replys(frame, env, monkeypatch):
    """Ctrl+L, Ctrl+Shift+B and Lists act on the row you're on, not on the
    chat that was open, or "No session loaded." (#971)."""
    from thechatplace.ui import main_frame
    _reply_with_links(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Blocked one")
    opened = []
    monkeypatch.setattr(main_frame.platform_paths, "open_url", opened.append)
    seen = _lists_shown(frame, monkeypatch, lambda dialog: dialog.current().open_selected())
    frame.on_links()
    assert pump(lambda: seen and opened)
    assert seen[0]["title"] == "Lists: Latest reply in Blocked one"
    assert (seen[0]["category"], seen[0]["scope"]) == ("links", "message")
    assert len(seen[0]["rows"]) == 1 and seen[0]["rows"][0].startswith("the notes, example.com/notes.")
    assert not seen[0]["can_change_scope"]
    assert opened == ["https://example.com/notes"]
    assert frame._express_open and frame._express_selected().title == "Blocked one"

    seen = _lists_shown(frame, monkeypatch)
    frame.on_code_blocks()
    assert pump(lambda: seen)
    assert seen[0]["category"] == "code" and len(seen[0]["rows"]) == 1
    frame.on_lists()  # on the kind used last
    assert pump(lambda: len(seen) == 2)
    assert seen[1]["category"] == "code"


def test_lists_in_express_says_to_open_the_chat_for_the_rest(frame, env, monkeypatch):
    replies(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Blocked one")
    seen = _lists_shown(frame, monkeypatch)
    for handler, what in ((frame.on_tasks, "tasks"), (frame.on_changes, "changed files"),
                          (frame.on_subagents, "subagents")):
        handler()
        assert env["feedback"][-1] == f"Open Blocked one first to list its {what}."
    frame.chat_list.SetSelection(wx.NOT_FOUND)
    frame.on_links()
    assert env["feedback"][-1] == "No chat selected."
    assert not seen


def test_lists_in_express_needs_the_whole_reply_and_no_other_dialog(frame, env, monkeypatch):
    """A row keeps one line of the reply, without its links: a reply that
    can't be read whole isn't said to have none. And a dialog opened while it
    was read doesn't get this one over it."""
    _reply_with_links(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Blocked one")
    seen = _lists_shown(frame, monkeypatch)
    monkeypatch.setattr(frame.sessions, "last_reply", lambda info: "")
    env["feedback"].clear()
    frame.on_links()
    assert pump(lambda: env["feedback"])
    assert env["feedback"] == ["Open Blocked one first to list its links."]
    env["feedback"].clear()
    monkeypatch.setattr(frame, "_open_modal", lambda: frame)
    frame.on_code_blocks()
    assert pump(lambda: env["feedback"])
    assert env["feedback"][0].startswith("Code Blocks: another window is open.")
    assert not seen


def test_lists_in_express_on_a_chat_with_no_reply(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-b", [user_text("Name it")])
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Blocked one")
    seen = _lists_shown(frame, monkeypatch)
    frame.on_links()
    assert env["feedback"][-1] == "Blocked one has no reply yet."
    assert not seen


def test_columns_dialog_opens_expresss_own(frame, env, monkeypatch):
    from thechatplace.ui import dialogs
    replies(env)
    turn_on(frame)
    open_express(frame)
    seen = {}

    def show(self):
        seen["title"] = self.GetTitle()
        seen["available"] = list(self.available.GetStrings())
        self._shown = ["status", "title"]
        return wx.ID_OK
    monkeypatch.setattr(dialogs.SessionColumnsDialog, "ShowModal", show)
    frame.on_session_columns()
    assert seen["title"] == "Express Columns"
    # Status is shown at first now; Kind is one still to add.
    assert "Kind (desktop app, Cowork, terminal or The Chat Place)" in seen["available"]
    assert frame.speech.express_fields == ["status", "title"]
    first = frame._express_rows[frame._express_keys[0]]
    assert frame.chat_list.GetString(0) == express_text.row_text(first, ["status", "title"])


@pytest.fixture
def focus(frame, monkeypatch):
    """Where the keyboard is, as the (hidden) window is told: ``window``, and
    ``set``, each control given the focus."""
    state = {"window": None, "set": []}

    def give(name):
        state["window"] = getattr(frame, name)
        state["set"].append(name)
    for name in ("session_list", "chat_list", "express_note"):
        monkeypatch.setattr(getattr(frame, name), "SetFocus", lambda n=name: give(n))
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: state["window"]))
    # Your window, though it's never shown: the list control asks.
    monkeypatch.setattr(frame, "IsActive", lambda: True)
    return state


def columns_dialog(frame, monkeypatch, focus, answer, fields=None, during=lambda: None):
    """Express Columns, answered: it has the focus while it's open, ``during``
    happens then, and the window has no focus of its own as it closes."""
    from thechatplace.ui import dialogs

    def show(self):
        focus["window"], focus["set"][:] = self.shown, []
        during()
        if fields:
            self._shown = list(fields)
        focus["window"] = None
        return answer
    monkeypatch.setattr(dialogs.SessionColumnsDialog, "ShowModal", show)


@pytest.mark.parametrize("answer, fields", [
    (wx.ID_CANCEL, None), (wx.ID_OK, None), (wx.ID_OK, ["status", "title"])],
    ids=["cancel", "ok-unchanged", "ok-changed"])
@pytest.mark.parametrize("where", ["chat_list", "express_note"])
def test_express_columns_goes_back_to_where_it_was_opened(frame, env, monkeypatch, focus,
                                                          where, answer, fields):
    """#802, by the menu's own event, with a refresh while it's open."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Blocked one")
    select(frame, "Quiet one")
    focus["window"] = getattr(frame, where)
    refreshed = []

    def refresh():
        frame.refresh_sessions()
        settle(frame)
        refreshed.append(True)
    columns_dialog(frame, monkeypatch, focus, answer, fields, during=refresh)
    frame.ProcessEvent(wx.CommandEvent(wx.wxEVT_MENU,
                                       frame.menu_items["session_list_columns"].GetId()))
    assert refreshed
    assert focus["window"] is getattr(frame, where)
    assert focus["set"] == [where]  # there once, not by way of another control
    # Still on the same row of each list.
    assert frame._express_selected().title == "Blocked one"
    assert "Quiet one" in frame.session_list.GetStringSelection()


def test_the_session_lists_own_columns_with_express_open(frame, env, monkeypatch, focus):
    """From the session list, its own columns, not Express's (#820): what you
    choose is there, Express's rows are left alone, and Express stays open."""
    from thechatplace.ui import dialogs
    replies(env)
    turn_on(frame)
    open_express(frame)
    select(frame, "Quiet one")
    focus["window"], focus["set"][:] = frame.session_list, []
    express_fields, express_rows = list(frame.speech.express_fields), frame.chat_list.GetStrings()
    seen = {}

    def show(self):
        seen["title"] = self.GetTitle()
        self._shown = ["title"]
        return wx.ID_OK
    monkeypatch.setattr(dialogs.SessionColumnsDialog, "ShowModal", show)
    frame.on_session_columns()
    assert seen["title"] == "Session List Columns"
    assert frame.speech.session_fields == ["title"]
    assert frame.session_list.GetStringSelection().startswith("Quiet one")
    assert frame._express_open and frame.speech.express_fields == express_fields
    assert frame.chat_list.GetStrings() == express_rows
    assert env["feedback"][-1].startswith("Session list columns saved.")


def test_express_columns_leaves_focus_that_is_already_back(frame, env, monkeypatch, focus):
    from thechatplace.ui import dialogs
    replies(env)
    turn_on(frame)
    open_express(frame)
    focus["window"], focus["set"][:] = frame.chat_list, []
    # Windows gives it back as the dialog closes.
    monkeypatch.setattr(dialogs.SessionColumnsDialog, "ShowModal", lambda self: wx.ID_CANCEL)
    frame.on_session_columns()
    assert focus["window"] is frame.chat_list and not focus["set"]


def test_express_columns_ok_writes_the_rows_before_the_dialog_closes(frame, env, monkeypatch,
                                                                     focus):
    """#857: the rows were written after OK, under the focus Windows had put
    back, and JAWS read your row twice. They're written as OK is pressed,
    while the dialog has the focus, and not again after."""
    from thechatplace.ui import dialogs
    replies(env)
    turn_on(frame)
    open_express(frame)
    row = row_of(frame, "Blocked one")
    seen = {}

    def show(self):
        focus["window"] = self.shown
        self._shown = ["title", "status"]
        event = wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK)
        self._ok_pressed(event)
        seen["during"] = frame.chat_list.GetString(row)
        focus["window"] = frame.chat_list  # Windows puts it back as it closes
        return wx.ID_OK
    monkeypatch.setattr(dialogs.SessionColumnsDialog, "ShowModal", show)
    written = []
    real = frame._express_fill
    monkeypatch.setattr(frame, "_express_fill", lambda **kw: (written.append(kw), real(**kw)))
    frame.on_session_columns()
    assert seen["during"].startswith("Blocked one")
    assert seen["during"] == frame.chat_list.GetString(row)
    assert written == [{"frozen": True}]  # once, as OK was pressed
    assert frame.speech.express_fields == ["title", "status"]
    assert focus["window"] is frame.chat_list
    assert env["feedback"][-1].startswith("Express columns saved.")


@pytest.mark.parametrize("back", [True, False], ids=["windows-put-it-back", "nowhere"])
def test_express_reply_leaves_focus_already_back_alone(frame, env, monkeypatch, focus, back):
    """#805: after R, the list was given the focus again even when Windows
    had already put it back, which can read the row twice."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Blocked one")
    monkeypatch.setattr(frame, "_can_edit", lambda info: True)

    class Reply:
        def __init__(self, *args, **kwargs):
            self.text = None

        def ShowModal(self):
            focus["set"][:] = []
            focus["window"] = frame.chat_list if back else None
            return wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr(express_ui, "ExpressReplyDialog", Reply)
    frame.express_reply()
    assert focus["window"] is frame.chat_list
    assert focus["set"] == ([] if back else ["chat_list"])


def test_express_columns_goes_to_express_when_where_it_opened_is_hidden(frame, env, monkeypatch,
                                                                        focus):
    replies(env)
    turn_on(frame)
    open_express(frame)
    button = wx.Button(frame.session_view, label="Gone by then")
    focus["window"] = button
    columns_dialog(frame, monkeypatch, focus, wx.ID_CANCEL, during=button.Hide)
    frame.on_session_columns()
    assert focus["set"] == ["chat_list"]


@pytest.mark.parametrize("answer", [wx.ID_OK, wx.ID_CANCEL], ids=["ok", "cancel"])
@pytest.mark.parametrize("change", ["off", "first"])
@pytest.mark.parametrize("where", ["express_note", "chat_list"])
def test_express_columns_rewrites_the_row_you_are_on_once(frame, env, monkeypatch, focus,
                                                          where, change, answer):
    """Only Last activity changed: the selected row, held for its clock, kept
    its old text until you left it. Written once, before focus goes back, and
    held for the clock again after; Cancel writes nothing."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    row = row_of(frame, "Blocked one")
    before = frame.chat_list.GetString(row)
    assert "active just now" in before
    old = list(frame.speech.express_fields)
    rest = [f for f in old if f != "activity"]
    fields = rest if change == "off" else ["activity"] + rest
    assert "activity" in old and fields != old
    focus["window"] = getattr(frame, where)
    written = []
    backing = frame.chat_rows._backing
    write = backing._set_row_text
    monkeypatch.setattr(backing, "_set_row_text", lambda i, *args, **kwargs: (
        written.append((i, focus["window"])), write(i, *args, **kwargs)))
    columns_dialog(frame, monkeypatch, focus, answer, fields)
    frame.on_session_columns()
    mine = [window for i, window in written if i == row]
    after = frame.chat_list.GetString(row)
    if answer == wx.ID_CANCEL:
        assert not written and after == before
        assert frame.speech.express_fields == old
    else:
        assert mine == [None]  # once, with focus not back yet
        assert after.startswith("active just now") if change == "first" else "active" not in after
    assert focus["window"] is getattr(frame, where) and focus["set"] == [where]
    assert frame.chat_list.GetSelection() == row
    # An hour on: the rows' ages change, and the one you're on is held while
    # you're in the list, where writing it would have it read again.
    written.clear()
    now = express_ui.time.time() + 3600
    monkeypatch.setattr(express_ui, "time", SimpleNamespace(time=lambda: now))
    frame._express_fill(frozen=True)
    if where == "chat_list" and wx.Platform == "__WXMSW__":
        assert row not in [i for i, _window in written]
        assert frame.chat_list.GetString(row) == after
    assert bool(written) == ("activity" in frame.speech.express_fields)


def test_express_columns_goes_to_the_messages_when_a_chat_opened_under_it(frame, env, monkeypatch,
                                                                          focus):
    """A Codex or Copilot chat made in the background opens in Express's place
    while the dialog is up: the note you were on is in a hidden panel, though
    its own IsShown still says yes."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    info = frame._current_info(frame._express_keys[0])
    focus["window"] = frame.express_note
    columns_dialog(frame, monkeypatch, focus, wx.ID_CANCEL,
                   during=lambda: frame.open_session(info))
    frame.on_session_columns()
    assert not frame._express_open and frame.express_note.IsShown()
    assert focus["window"] is frame.chat_list
    settle(frame)


def on_the_oldest(frame, count=2):
    """On the chat with the oldest activity, with more chats than Express
    shows, so the next refresh finds yours isn't one of the newest."""
    newest_first(frame)
    frame._express_fill(frozen=False)
    oldest = frame._express_listed(frame._in_current_view(list(frame._snapshot.sessions)))[-1]
    row_of(frame, oldest.title)
    assert frame.chat_list.GetSelection() > 0  # not where a reset would put you
    frame.speech.express_count = count
    assert len(frame._express_keys) > count
    return oldest.key


def still_on(frame, key):
    return (frame._express_keys[frame.chat_list.GetSelection()] == key
            and frame._express_selected().key == key)


def test_a_refresh_during_express_columns_keeps_you_on_your_chat(frame, env, monkeypatch, focus):
    replies(env)
    turn_on(frame)
    open_express(frame)
    key = on_the_oldest(frame)
    focus["window"] = frame.chat_list
    seen = []

    def refresh():
        for _ in range(2):  # kept by the next one too, not only the first
            frame.refresh_sessions()
            settle(frame)
            seen.append(still_on(frame, key))
    columns_dialog(frame, monkeypatch, focus, wx.ID_CANCEL, during=refresh)
    frame.on_session_columns()
    assert seen == [True, True] and still_on(frame, key)


def test_a_refresh_during_a_reply_keeps_you_on_your_chat(frame, env, monkeypatch, focus):
    replies(env)
    turn_on(frame)
    open_express(frame)
    key = on_the_oldest(frame)
    monkeypatch.setattr(frame, "_can_edit", lambda info: True)
    focus["window"] = frame.chat_list
    seen = []

    class Reply:
        def __init__(self, *args, **kwargs):
            self.text = None

        def ShowModal(self):
            focus["window"] = None
            frame.refresh_sessions()
            settle(frame)
            seen.append(still_on(frame, key))
            return wx.ID_CANCEL

        def Destroy(self):
            pass
    monkeypatch.setattr(express_ui, "ExpressReplyDialog", Reply)
    frame.express_reply()
    assert seen == [True] and still_on(frame, key)
    assert focus["window"] is frame.chat_list


@pytest.mark.skipif(sys.platform == "darwin", reason="a Mac's CI runner may not let a test post keys")
def test_enter_starts_a_new_line_in_the_reply_box_and_ctrl_enter_sends(frame, monkeypatch):
    """Real keys, as in the reply box: Enter sent here at first, and messages
    went before they were finished. Windows gives a Ctrl+Enter nobody takes to
    the default button, Send, whatever else is held with it."""
    sent, seen, beeps = [], {}, []
    monkeypatch.setattr(wx, "Bell", lambda: beeps.append(1))
    frame.Show()
    frame.Raise()
    pump(lambda: False, timeout=0.2)
    box = ExpressReplyDialog(frame, "Reply to Quiet one (Claude)",
                             lambda text: sent.append(text) or True)
    keys = wx.UIActionSimulator()

    def lines():
        return [line.lower() for line in box.text.GetValue().splitlines()]

    # (what to wait for, the key then pressed). Each key only once the last
    # has arrived, so a slow machine is waited for rather than guessed at.
    steps = [
        (lambda: wx.Window.FindFocus() is box.text, (ord("A"), 0)),
        (lambda: lines() == ["a"], (wx.WXK_RETURN, 0)),
        (lambda: box.text.GetNumberOfLines() == 2, (ord("B"), 0)),
        (lambda: lines() == ["a", "b"], (wx.WXK_RETURN, wx.MOD_CONTROL | wx.MOD_SHIFT)),
        (lambda: len(beeps) == 1, (wx.WXK_RETURN, wx.MOD_CONTROL | wx.MOD_ALT)),
        (lambda: len(beeps) == 2, (wx.WXK_RETURN, wx.MOD_CONTROL)),
    ]

    def run(tries=200):
        if seen.get("over"):
            return
        ready, (key, modifiers) = steps[0]
        if sent or not ready():
            if sent or not tries:
                seen["stuck"] = (len(steps), box.text.GetValue(), list(sent), len(beeps))
                box.EndModal(wx.ID_ABORT)  # nothing more is pressed
            else:
                wx.CallLater(25, run, tries - 1)
            return
        steps.pop(0)
        keys.Char(key, modifiers)
        if steps:
            wx.CallLater(50, run)
    wx.CallLater(50, run)
    guard = wx.CallLater(30000, lambda: box.EndModal(wx.ID_ABORT))
    try:
        result = box.ShowModal()
    finally:
        seen["over"] = True
        guard.Stop()
        box.Destroy()
    assert "stuck" not in seen, seen
    assert not steps and result == wx.ID_OK
    assert [text.lower().splitlines() for text in sent] == [["a", "b"]]


@pytest.mark.parametrize("code", [wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER], ids=["Enter", "keypad"])
@pytest.mark.parametrize("ctrl, shift, alt, what", [
    (False, False, False, "line"), (False, True, False, "line"), (True, False, False, "sends"),
    (True, True, False, "beeps"), (True, False, True, "beeps")])
def test_only_ctrl_enter_sends_from_the_express_reply_box(frame, monkeypatch, code, ctrl, shift,
                                                          alt, what):
    sent, beeps = [], []
    monkeypatch.setattr(wx, "Bell", lambda: beeps.append(1))
    box = ExpressReplyDialog(frame, "Reply to Quiet one (Claude)",
                             lambda text: bool(sent.append(text)), text="Half a thought")

    def press(focus):
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: focus))
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(code)
        event.SetControlDown(ctrl)
        event.SetShiftDown(shift)
        event.SetAltDown(alt)
        box._on_key(event)
        return event.GetSkipped()
    try:
        skipped = press(box.text)
        assert sent == (["Half a thought"] if what == "sends" else [])
        assert len(beeps) == (what == "beeps")
        # The box has an Enter that starts a line. One with Ctrl is always
        # taken: left alone, Windows would press Send for it.
        assert skipped is (what == "line")
        # On Cancel, nothing here sends.
        sent.clear()
        press(box.FindWindow(wx.ID_CANCEL))
        assert sent == []
    finally:
        box.Destroy()


def test_a_line_shift_enter_started_goes_as_a_line_break(frame):
    """Shift+Enter in a Windows RichEdit starts the line with a vertical tab
    (seen with real keys in the VM); it goes as a line break, not as \\v."""
    sent = []
    box = ExpressReplyDialog(frame, "Reply to Quiet one (Claude)",
                             lambda text: bool(sent.append(text)), text="alpha\nbravo\vcharlie")
    try:
        box.on_send()
        assert sent == ["alpha\nbravo\ncharlie"]
    finally:
        box.Destroy()


@pytest.mark.parametrize("where", [None, "session_list", "chat_list"])
def test_a_refresh_keeps_you_on_your_chat_wherever_the_focus_is(frame, env, focus, where):
    """None: another app in front, or focus in no window of ours."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    key = on_the_oldest(frame)
    focus["window"] = getattr(frame, where) if where else None
    for _ in range(2):
        frame.refresh_sessions()
        settle(frame)
        assert still_on(frame, key)
    # Asking for the first chat (Enter on the Express row) is what resets it.
    frame.open_express()
    assert frame.chat_list.GetSelection() == 0
    assert len(frame._express_keys) == 2 and key not in frame._express_keys


def test_the_order_holds_in_a_dialog_and_is_put_right_behind_another_app(frame, env, monkeypatch,
                                                                         focus):
    replies(env)
    turn_on(frame)
    open_express(frame)
    newest_first(frame)
    frame._express_fill(frozen=False)
    before = list(frame._express_keys)
    row_of(frame, frame._express_rows[before[1]].title)
    last = frame._express_rows[before[-1]]
    _set_chat(frame, last.title, last_activity_ms=last.last_activity_ms + 10_000_000)
    modal = [True]
    monkeypatch.setattr(frame, "_modal_open", lambda: modal[0])
    focus["window"] = None
    frame._express_fill()
    assert frame._express_keys == before and still_on(frame, before[1])
    modal[0] = False
    frame._express_fill()
    assert frame._express_keys[0] == last.key and still_on(frame, before[1])


@pytest.mark.parametrize("where", [None, "chat_list"])
@pytest.mark.parametrize("how", ["hidden", "deleted"])
def test_a_hidden_or_deleted_chat_still_leaves(frame, env, focus, where, how):
    replies(env)
    turn_on(frame)
    open_express(frame)
    key = on_the_oldest(frame)
    focus["window"] = getattr(frame, where) if where else None
    frame._express_fill()
    assert still_on(frame, key)
    if how == "hidden":
        frame.hidden.hide(key)
    else:
        frame._snapshot.sessions[:] = [s for s in frame._snapshot.sessions if s.key != key]
    frame._express_fill()
    assert key not in frame._express_keys and len(frame._express_keys) == 2
    assert 0 <= frame.chat_list.GetSelection() < 2


@pytest.mark.parametrize("where", [None, "chat_list"])
def test_a_chat_whose_status_leaves_the_view_stays_while_you_are_on_it(frame, env, focus, where):
    """With only Needs you ticked, the chat you're on is answered: it stays,
    until you hide it or change the filter. None: a dialog or another app."""
    from thechatplace.sessions import IDLE, NEEDS_YOU
    from old_views import VIEW_NEEDS_YOU, VIEW_WORKING
    replies(env)
    frame._set_filter(sf.from_old_view(VIEW_NEEDS_YOU, frame._filter_context()))
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Blocked one")
    key = frame._express_keys[0]
    _set_chat(frame, "Blocked one", state=IDLE, detail="")
    focus["window"] = getattr(frame, where) if where else None
    for _ in range(2):
        frame._express_fill()
        assert frame._express_keys == [key] and still_on(frame, key)
    frame.hidden.hide(key)
    frame._express_fill()
    assert frame._express_keys == []
    frame.hidden.show(key)
    _set_chat(frame, "Blocked one", state=NEEDS_YOU)
    frame._express_fill()
    if where is None:  # elsewhere: not meant by a command until you've heard it
        assert frame._express_selected() is None
    frame._express_focused(wx.FocusEvent(wx.wxEVT_SET_FOCUS))  # back in the list
    assert frame._express_keys == [key] and still_on(frame, key)
    frame._express_fill()
    frame._set_filter(sf.from_old_view(VIEW_WORKING, frame._filter_context()))
    frame._express_fill()
    assert frame._express_keys == []


def answered_in_needs_you(frame, env):
    """On "Blocked one" in Needs You, with "Quiet one" above or below it
    needing you too; then yours is answered, with you in Express."""
    from thechatplace.sessions import IDLE, NEEDS_YOU
    from old_views import VIEW_NEEDS_YOU
    replies(env)
    frame._set_filter(sf.from_old_view(VIEW_NEEDS_YOU, frame._filter_context()))
    turn_on(frame)
    _set_chat(frame, "Quiet one", state=NEEDS_YOU)
    open_express(frame)
    assert len(frame._express_keys) == 2
    key = frame._express_keys[row_of(frame, "Blocked one")]
    _set_chat(frame, "Blocked one", state=IDLE, detail="")
    return key, next(k for k in frame._express_keys if k != key)


@pytest.mark.parametrize("where", ["chat_list", "express_note", "activity_check", "new_btn",
                                   "refresh_btn", "status_text", "dialog", "another app"])
def test_an_answered_chat_stays_while_you_are_not_in_the_session_list(frame, env, monkeypatch,
                                                                      focus, where):
    focus["window"] = frame.chat_list
    key, other = answered_in_needs_you(frame, env)
    focus["window"] = getattr(frame, where, None)
    monkeypatch.setattr(frame, "_modal_open", lambda: where == "dialog")
    for _ in range(2):
        frame._update_session_list(frame._in_current_view(list(frame._snapshot.sessions)))
        assert still_on(frame, key) and set(frame._express_keys) == {key, other}


def test_an_answered_chat_goes_once_you_move_to_another_row(frame, env, focus):
    focus["window"] = frame.chat_list
    key, other = answered_in_needs_you(frame, env)
    frame._express_fill()
    frame.chat_list.SetSelection(frame._express_keys.index(other))
    _moved(frame.chat_list)
    frame._express_fill()
    assert frame._express_keys == [other] and still_on(frame, other)


def test_an_answered_chat_goes_when_you_are_back_in_the_session_list(frame, env, focus):
    """At once, not at a later refresh. The selection has to move: no command
    means the new chat until you're in Express's list, which reads its row."""
    focus["window"] = frame.chat_list
    key, other = answered_in_needs_you(frame, env)
    frame._express_fill()
    assert still_on(frame, key)
    focus["window"] = frame.session_list
    frame._express_session_list_focused(wx.FocusEvent(wx.wxEVT_SET_FOCUS))
    assert pump(lambda: frame._express_keys == [other])
    # Straight to the note (Ctrl+3), past the list: F2, Properties and the
    # rest, and R, have no chat to act on.
    focus["window"] = frame.express_note
    assert frame._express_selected() is None and frame._selected_session() is None
    env["feedback"].clear()
    frame.on_rename()
    assert "selected" in env["feedback"][-1].lower()
    # In the list, its row read as you land: that chat, there and after.
    focus["window"] = frame.chat_list
    frame._express_focused(wx.FocusEvent(wx.wxEVT_SET_FOCUS))
    assert still_on(frame, other)
    focus["window"] = frame.express_note
    assert frame._selected_session().key == other


def test_the_focus_passing_through_the_session_list_lets_nothing_go(frame, env, focus):
    """The window coming forward can put it there for a moment."""
    focus["window"] = frame.chat_list
    key, _other = answered_in_needs_you(frame, env)
    frame._express_fill()
    frame._express_session_list_focused(wx.FocusEvent(wx.wxEVT_SET_FOCUS))
    done = []
    wx.CallAfter(done.append, True)
    assert pump(lambda: done)
    assert still_on(frame, key) and len(frame._express_keys) == 2


@pytest.mark.parametrize("where", ["chat_list", "express_note"])
def test_an_answered_chat_goes_on_f5(frame, env, monkeypatch, focus, where):
    """Through the window's own refresh; in the list you're on the chat that
    took its place, and from the note nothing is meant until you're back."""
    from thechatplace.ui import main_frame
    focus["window"] = frame.chat_list
    key, other = answered_in_needs_you(frame, env)
    frame._express_fill()
    focus["window"] = getattr(frame, where)
    calls = []
    fill = frame._express_fill
    monkeypatch.setattr(frame, "_express_fill",
                        lambda **kw: (calls.append(kw.get("let_go")), fill(**kw)))
    # The snapshot as it is, so the chats made to need you aren't read again.
    monkeypatch.setattr(main_frame.MainFrame, "_agent_rows", lambda self, rows: rows)
    frame._apply_snapshot(frame._snapshot, [], {}, False)
    assert calls == [False] and still_on(frame, key)
    frame._apply_snapshot(frame._snapshot, [], {}, True, True)
    assert calls == [False, True] and frame._express_keys == [other]
    if where == "chat_list":
        assert still_on(frame, other)
    else:
        assert frame._express_selected() is None


def test_a_chat_hidden_while_you_are_elsewhere_leaves_nothing_to_act_on(frame, env, focus):
    replies(env)
    turn_on(frame)
    open_express(frame)
    key = on_the_oldest(frame)
    focus["window"] = frame.express_note
    frame._express_fill()
    assert frame._express_selected().key == key  # the one you heard, still
    frame.hidden.hide(key)
    frame._express_fill()
    assert frame._express_selected() is None
    frame._express_fill()
    assert frame._express_selected() is None  # not forgotten by the next refresh
    frame.open_express()
    assert frame._express_selected() is not None


@pytest.mark.skipif(wx.Platform != "__WXMSW__", reason="Windows' list box caret")
def test_rewriting_the_row_above_keeps_focus_on_the_selected_row(frame, env):
    """bld02: on Express's last row, rewriting a row above it moved Windows'
    caret onto the row above while the selection stayed on the last row, so a
    screen reader read the row above. Measured in the test VM: only with the
    last row selected. The real list boxes, the real calls: wx's SetString
    alone moves it (so this test can't pass without the bug), and every
    list's set_row_text, the session list's too, puts it back."""
    import ctypes
    from thechatplace.ui.a11y import set_row_text
    lb_getcaretindex = 0x019F
    for listbox in (frame.chat_list, frame.session_list):
        handle = listbox.GetHandle()
        caret = lambda: ctypes.windll.user32.SendMessageW(handle, lb_getcaretindex, 0, 0)  # noqa: E731
        listbox.Set([f"Row {n}" for n in range(8)])
        listbox.SetSelection(7)
        assert caret() == 7
        listbox.SetString(5, "Row 5, plain SetString")
        assert listbox.GetSelection() == 7 and caret() == 6, "the bug this guards against"
        # Afresh, with the caret on the selected row again.
        listbox.Set([f"Row {n}" for n in range(8)])
        listbox.SetSelection(7)
        assert caret() == 7
        set_row_text(listbox, 6, "Row 6, now working")
        assert listbox.GetCount() == 8  # the spare row is gone again
        assert listbox.GetString(6) == "Row 6, now working"
        assert listbox.GetSelection() == 7 and caret() == 7
        # A middle row selected: nothing moves, nothing to put back.
        listbox.SetSelection(4)
        set_row_text(listbox, 3, "Row 3 again")
        assert listbox.GetSelection() == 4 and caret() == 4


@pytest.mark.skipif(wx.Platform != "__WXMSW__", reason="Windows' list box caret")
def test_select_row_puts_windows_caret_back(frame, env):
    """What Windows does, so select_row's reasons stay true: a row deleted
    above the selected one moves the selection and not the caret, and
    LB_SETCARETINDEX can't move it, but selecting the same row again does."""
    import ctypes
    from thechatplace.platform_paths import list_box_caret
    from thechatplace.ui.a11y import select_row
    for listbox in (frame.chat_list, frame.session_list):
        handle = listbox.GetHandle()
        state = lambda: (listbox.GetSelection(), list_box_caret(handle))  # noqa: B023,E731
        for count, on, gone, broken in ((5, 1, [0], (0, 1)), (8, 4, [1, 0], (2, 4))):
            listbox.Set([f"Row {n}" for n in range(count)])
            listbox.SetSelection(on)
            assert state() == (on, on)
            for row in gone:
                listbox.Delete(row)
            assert state() == broken, "the bug this guards against"
            assert ctypes.windll.user32.SendMessageW(handle, 0x019E, broken[0], 0) == -1
            assert state() == broken  # LB_SETCARETINDEX did nothing
            select_row(listbox, broken[0])
            assert state() == (broken[0], broken[0])


@pytest.mark.parametrize("count, on, gone", [
    (5, 2, [0]), (5, 1, [0]), (5, 4, [0]), (8, 4, [0, 1, 6]), (8, 4, [6]), (3, 1, [0, 2]),
    (60, 30, [3, 5]), (5, 2, [])])
def test_rows_go_without_moving_windows_caret(frame, env, monkeypatch, count, on, gone):
    """Your row stays selected with Windows' caret on it, and nothing selects
    it again, which is what would be read: the rows left are the right ones."""
    from thechatplace.platform_paths import list_box_caret
    from thechatplace.ui.a11y import delete_rows, select_row
    listbox = frame.chat_list
    listbox.Set([f"Row {n}" for n in range(count)])
    listbox.SetSelection(on)
    selected = []
    real = listbox.SetSelection
    monkeypatch.setattr(listbox, "SetSelection", lambda row: (selected.append(row), real(row)))
    delete_rows(listbox, gone)
    row = on - sum(1 for r in gone if r < on)
    assert list(listbox.GetStrings()) == [f"Row {n}" for n in range(count) if n not in gone]
    if wx.Platform == "__WXMSW__":
        assert (listbox.GetSelection(), list_box_caret(listbox.GetHandle())) == (row, row)
        select_row(listbox, row)
        assert selected == []
    else:
        select_row(listbox, row)
    assert listbox.GetStringSelection() == f"Row {on}"


def test_every_row_in_sight_can_go(app):
    """Scrolled away from your row, with every row from the first in sight to
    the end going, and one above yours: the row to scroll to was one past the
    last, which wx refuses, after the rows had changed."""
    from thechatplace.ui.a11y import delete_rows, select_row
    parent = wx.Frame(None, size=(300, 200))
    try:
        listbox = wx.ListBox(parent, size=(200, 60))
        listbox.Set([f"Row {n}" for n in range(20)])
        listbox.SetSelection(3)
        listbox.SetFirstItem(12)
        if wx.Platform == "__WXMSW__":
            assert listbox.GetTopItem() == 12
        delete_rows(listbox, [0, *range(12, 20)])
        select_row(listbox, 2)
        assert list(listbox.GetStrings()) == [f"Row {n}" for n in range(1, 12)]
        assert listbox.GetStringSelection() == "Row 3"
    finally:
        parent.Destroy()


def test_rows_half_written_act_on_no_chat_until_the_next_refresh(frame, env, monkeypatch, focus):
    """Something raises while the rows are written: which chat a row is isn't
    known, so Enter and R mean none, and the next refresh puts it right."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    focus["window"] = frame.chat_list
    row_of(frame, "Blocked one")
    frame.hidden.hide(frame._express_keys[0] if frame._express_rows[
        frame._express_keys[0]].title != "Blocked one" else frame._express_keys[1])

    backing = frame.chat_rows._backing
    real = backing._delete

    def breaks(rows):
        frame.chat_list.Delete(0)
        raise RuntimeError("half written")
    monkeypatch.setattr(backing, "_delete", breaks)
    with pytest.raises(RuntimeError, match="half written"):
        frame._express_fill()
    assert frame._express_selected() is None
    env["feedback"].clear()
    frame.express_open_chat()
    frame.express_reply()
    assert env["feedback"] == ["No chat selected."] * 2 and frame._express_open
    monkeypatch.setattr(backing, "_delete", real)  # not undo(): env's go with it
    frame._express_fill()
    assert len(frame._express_keys) == frame.chat_list.GetCount() == 2
    for row, key in enumerate(frame._express_keys):
        assert frame.chat_list.GetString(row).startswith(frame._express_rows[key].title)
    assert 0 <= frame.chat_list.GetSelection() < 2


def test_deleting_the_selected_row_leaves_it_to_the_caller(frame, env):
    from thechatplace.ui.a11y import delete_rows, select_row
    listbox = frame.chat_list
    listbox.Set(["Row 0", "Row 1", "Row 2", "Row 3"])
    listbox.SetSelection(1)
    delete_rows(listbox, [0, 1])
    assert list(listbox.GetStrings()) == ["Row 2", "Row 3"]
    select_row(listbox, 0)
    assert listbox.GetStringSelection() == "Row 2"


@pytest.mark.skipif(wx.Platform != "__WXMSW__", reason="Windows' accessibility events")
def test_a_row_gone_from_above_sends_one_focus_event_for_its_new_place(app):
    """What Windows tells a screen reader, on a list that has the focus: rows
    destroyed and created, never SELECTION, and FOCUS once, on your row's new
    child id, which NVDA otherwise didn't learn of (0.6.7 bld01, #822).
    Selecting a row is heard first, so what's heard means something."""
    import ctypes
    import time
    from ctypes import wintypes
    from thechatplace.platform_paths import list_box_caret
    from thechatplace.ui.a11y import delete_rows, select_row
    user32 = ctypes.WinDLL("user32")
    proc_type = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
                                   wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
    user32.SetWinEventHook.restype = wintypes.HANDLE
    user32.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE,
                                       proc_type, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
    user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
    heard = []
    parent = wx.Frame(None, size=(400, 300))
    listbox = wx.ListBox(parent)
    handle = listbox.GetHandle()

    @proc_type
    def proc(_hook, event, hwnd, _object, child, _thread, _when):
        if hwnd == handle and event in (0x8005, 0x8006):  # FOCUS, SELECTION
            heard.append((event, child))

    def deliver():  # the events, straight from Windows' queue: no event loop runs here
        message = wintypes.MSG()
        end = time.monotonic() + 0.4
        while time.monotonic() < end:
            while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(message))
                user32.DispatchMessageW(ctypes.byref(message))
            time.sleep(0.005)
    hook = user32.SetWinEventHook(0x8005, 0x8006, None, proc, 0, 0, 0)
    assert hook
    try:
        listbox.Set([f"Row {n}" for n in range(6)])
        parent.Show()
        parent.Raise()
        listbox.SetFocus()
        deliver()
        if user32.GetForegroundWindow() != parent.GetHandle():
            pytest.skip("the window couldn't come to the front, so it has no focus to lose")
        heard.clear()
        listbox.SetSelection(3)
        deliver()
        assert heard, "selecting a row should have been heard"
        heard.clear()
        delete_rows(listbox, [0, 5])
        assert listbox.GetSelection() == list_box_caret(handle) == 2
        select_row(listbox, 2)  # as every list does after its writes, in the same handler
        deliver()
        assert listbox.GetStringSelection() == "Row 3"
        assert heard == [(0x8005, 3)]
        heard.clear()
        # Down, as a key press arrives: the next row, and its focus event,
        # though it has the number yours had.
        user32.PostMessageW(wintypes.HWND(handle), 0x0100, 0x28, 0x01500001)
        deliver()
        assert listbox.GetStringSelection() == "Row 4"
        assert heard == [(0x8005, 4), (0x8006, 4)]
    finally:
        user32.UnhookWinEvent(hook)
        parent.Destroy()


def test_select_row_leaves_a_row_already_selected_alone(frame, env, monkeypatch):
    from thechatplace.ui.a11y import select_row
    frame.chat_list.Set(["One", "Two", "Three"])
    frame.chat_list.SetSelection(1)
    selected = []
    real = frame.chat_list.SetSelection
    monkeypatch.setattr(frame.chat_list, "SetSelection",
                        lambda row: (selected.append(row), real(row)))
    select_row(frame.chat_list, 1)
    assert selected == []
    select_row(frame.chat_list, 2)
    assert selected == [2] and frame.chat_list.GetSelection() == 2


@pytest.mark.parametrize("on", [1, 2])
def test_a_chat_gone_from_above_leaves_the_focus_on_your_row(frame, env, on):
    """While you're in Express (the order held), the first chat is hidden:
    you're still on your chat, and so is Windows' caret, not on the row
    below it, which a screen reader would read and arrowing start from."""
    from thechatplace.platform_paths import list_box_caret
    replies(env)
    turn_on(frame)
    open_express(frame)
    mine = frame._express_keys[on]
    frame.chat_list.SetSelection(on)
    frame.hidden.hide(frame._express_keys[0])
    frame._express_fill(frozen=True)
    assert len(frame._express_keys) == 2 and still_on(frame, mine)
    assert frame.chat_list.GetSelection() == on - 1
    if wx.Platform == "__WXMSW__":
        assert list_box_caret(frame.chat_list.GetHandle()) == on - 1



def test_text_used_in_the_list():
    assert express_text.REPLY_NOTE == "Press R to reply to the chat you're on."


def test_filter_sessions_lands_on_the_first_chat_not_express(frame, monkeypatch):
    """After OK, the first chat the filter shows, not Express's row above it
    (#548 review)."""
    turn_on(frame)

    class Chooses:
        def __init__(self, *a, apply=None, **k):
            self._apply = apply

        def ShowModal(self):
            self._apply(self.result)  # OK applies it before the dialog closes
            return wx.ID_OK

        def Destroy(self):
            pass
        result = sf.DEFAULT.with_cleared(sf.STATUS, {"idle"})
    monkeypatch.setattr("thechatplace.ui.main_frame.SessionFilterDialog", Chooses)
    frame.on_filter_sessions()
    assert frame._list_keys[0] == EXPRESS_KEY
    assert frame.session_list.GetSelection() == 1


# -- commands on the chat you're on, with none open ----------------------------------------


def _with_usage(env):
    """Two chats, each with its own context and cache."""
    def turn(session, folder, tokens):
        add_transcript(env, folder, session, [user_text("Hi"), {
            "type": "assistant", "uuid": session, "timestamp": "2026-10-07T03:00:00Z", "message": {
                "role": "assistant", "id": f"m-{session}", "model": "claude-opus-5-5",
                "content": [{"type": "text", "text": "Hello"}],
                "usage": {"input_tokens": 1000, "cache_read_input_tokens": tokens - 1000,
                          "output_tokens": 0}}}])
    turn("cli-a", "C:\\G\\Repo", 171_000)
    turn("cli-b", "C:\\G\\Repo", 40_000)


def _usage_shown(frame, monkeypatch):
    seen = []

    def modal(dialog):
        seen.append([dialog.list.GetString(i) for i in range(dialog.list.GetCount())])
        dialog.Destroy()
    monkeypatch.setattr(frame, "_modal", modal)
    return seen


def test_usage_in_express_is_the_chat_youre_on(frame, env, monkeypatch):
    """Ctrl+Shift+U said "no session is loaded" on an Express row (Kelly, Dec
    25): it's that chat's context and cache, and never another's."""
    _with_usage(env)
    turn_on(frame)
    open_express(frame)
    seen = _usage_shown(frame, monkeypatch)
    for title, tokens in (("Quiet one", "171,000"), ("Blocked one", "40,000")):
        row_of(frame, title)
        seen.clear()
        frame.on_usage()
        assert pump(lambda: seen)
        assert seen[0][0].startswith(f"{title}: Context: {tokens} tokens used"), seen
        assert seen[0][1].startswith("Cache: "), seen
        assert frame._express_open and frame._express_selected().title == title


def test_usage_in_express_isnt_shown_once_youre_on_another_chat(frame, env, monkeypatch):
    _with_usage(env)
    turn_on(frame)
    open_express(frame)
    seen = _usage_shown(frame, monkeypatch)
    jobs = []
    monkeypatch.setattr(frame, "_codex_work", lambda action, done: jobs.append((action, done)))
    row_of(frame, "Quiet one")
    frame.on_usage()
    frame.on_usage()  # pressed again while it's read: read once
    assert len(jobs) == 1
    row_of(frame, "Blocked one")
    action, done = jobs.pop()
    done(action(), False)
    assert not seen
    frame.on_usage()  # and the next one isn't held up
    _action, done = jobs.pop()
    env["feedback"].clear()
    done(None, True)
    assert not seen
    assert env["feedback"] == ["Couldn't read Blocked one, so its context isn't known."]


def test_usage_in_express_for_a_codex_chat_is_that_chats(frame, env, monkeypatch):
    replies(env)
    turn_on(frame)
    open_express(frame)
    seen = _usage_shown(frame, monkeypatch)
    row_of(frame, "Quiet one")
    here = frame._express_selected()
    codex = SimpleNamespace(**{**vars(here), "provider": "codex"})
    monkeypatch.setattr(frame, "_command_chat", lambda: codex)
    monkeypatch.setattr(frame, "_require_capability", lambda *a: True)
    monkeypatch.setattr(frame.sessions, "usage_lines", lambda info: ["Context 10% full.", "Plan"])
    frame.on_usage()
    assert pump(lambda: seen)
    assert seen[0] == ["Quiet one: Context 10% full.", "Plan"]


def test_usage_on_openai_credits_opens_with_the_chat_not_the_account():
    from thechatplace.usage import for_chat
    assert for_chat("Mine", ["Credits: $1.", "This chat: $0.10.", "Held $0."]) == [
        "Mine: $0.10.", "Credits: $1.", "Held $0."]


@pytest.mark.parametrize("provider", ["codex", "copilot"])
def test_a_chat_started_elsewhere_says_so_for_turn_status_and_stop(frame, env, monkeypatch, provider):
    """It said the action isn't available for Codex chats yet, which it is
    for those started here (0.6.9's bld06)."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Quiet one")
    here = frame._express_selected()
    other = dataclasses.replace(frame._current_info(here.key), provider=provider, source="terminal")
    monkeypatch.setattr(frame, "_command_chat", lambda: other)
    monkeypatch.setattr(frame, "_can_edit", lambda info: False)
    frame.on_turn_status()
    frame.on_stop()
    assert env["feedback"][-2:] == [
        "Quiet one was started outside The Chat Place, so it can't be followed here.",
        "Quiet one was started outside The Chat Place, so it can't be stopped here."]


def test_turn_status_and_stop_in_express_are_the_chat_youre_on(frame, env):
    replies(env)
    turn_on(frame)
    open_express(frame)
    calls = []

    def runner(name):
        return SimpleNamespace(cancel=lambda: calls.append(name), elapsed=lambda: 61,
                               last_activity="Running tests", steering=())
    frame._runners["own-1"] = runner("own-1")
    frame._queued["own-1"] = ["And then this"]
    row_of(frame, "Quiet one")
    frame.on_stop()  # another chat's turn is never the one stopped
    assert calls == [] and env["feedback"][-1] == "Nothing is running here in Quiet one."
    frame.on_turn_status()  # it's named, and then what is running
    assert env["feedback"][-1] == ("Nothing is running here in Quiet one. "
                                   "Working: Hub probe, 1 minute 1 second.")
    row_of(frame, "Hub probe")
    frame.on_turn_status()
    assert env["feedback"][-1].startswith("Hub probe: 1 message queued. Claude has been working")
    frame.on_stop()
    frame._runners.clear()
    assert calls == ["own-1"]
    assert "Stopping Hub probe." in env["feedback"][-1]
    assert env["feedback"][-1].endswith("Your queued message is back in its message box.")
    assert frame._drafts["own-1"] == "And then this" and not frame.reply_text.GetValue()


def test_answer_in_express_is_the_waiting_chat_youre_on(frame, env):
    replies(env)
    turn_on(frame)
    open_express(frame)
    frame._pending["other"] = [SimpleNamespace()]
    frame._pending["own-1"] = [SimpleNamespace()]
    row_of(frame, "Hub probe")
    assert frame._next_waiting_session() == "own-1"
    frame._pending.clear()


def test_commands_that_need_the_chat_open_say_so_by_name(frame, env):
    """Not "No session loaded", with a chat under you."""
    replies(env)
    turn_on(frame)
    open_express(frame)
    row_of(frame, "Quiet one")
    for handler, what in (
            (lambda: frame._set_activity(True), "to show its tool activity"),
            (frame.on_read_whole_chat, "to read it as a web page"),
            (frame._find_in_messages, "to find text in its messages"),
            (frame.on_attach_files, "to attach files to it"),
            (frame.on_insert_command, "to put a command or skill in its reply box"),
            (lambda: frame._feedback(frame._prompt_refused()), "to put a prompt in its reply box"),
            (frame.on_send_reply_to, "to send one of its replies to another chat"),
            (lambda: frame._rewind_source("retry"), "to retry from one of its messages")):
        env["feedback"].clear()
        handler()
        assert env["feedback"] == [f"Open Quiet one first {what}."]
    assert frame._express_open and not frame.activity_item.IsChecked()
