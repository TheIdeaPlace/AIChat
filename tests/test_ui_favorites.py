"""Favorites (#312) in the window: marking a message or a chat, what its row
says, the list of favorite messages and what it does, and chats that are
archived, hidden, deleted or gone. What's kept is ``test_favorites.py``'s."""
import dataclasses
import sys

import pytest

wx = pytest.importorskip("wx")

from records import assistant_block, text_block, tool_use_block, user_text  # noqa: E402
from test_ui_express import (focus, open_express, replies, row_of,  # noqa: E402,F401
                             turn_on)
from test_ui_hidden import (_agent_conversation, env, fake_runner, frame,  # noqa: E402,F401
                            in_messages, row_name, select, settle)
import test_ui_topics as topics  # noqa: E402
from fake_env import add_desktop, add_transcript, pump  # noqa: E402
from thechatplace.favorites import FavoriteChat, FavoritesStore, message_favorite  # noqa: E402
from thechatplace.ui.favorites_host import TOPIC_GONE  # noqa: E402
from thechatplace.ui_text import key_name  # noqa: E402
from thechatplace.transcript import ASSISTANT, ChatMessage  # noqa: E402

FENCE = "`" * 3
CODE = (f"Two ways:\n\n{FENCE}python\nprint(1)\n{FENCE}\n\n"
        f"or\n\n{FENCE}bash\necho hi\n  echo there\n{FENCE}\nDone.")


def load(frame, env):
    """Quiet one, loaded: a question, an answer with two code blocks, thanks."""
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Show me"), assistant_block(text_block(CODE), "m1"), user_text("Thanks")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 3)


def mark(frame, monkeypatch, row):
    """Ctrl+D on that message, in the messages list."""
    in_messages(frame, monkeypatch)
    frame.chat_rows.focus_on(frame._chat_row_keys[row])
    frame.on_favorite()


def in_sessions(frame, monkeypatch):
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: frame.session_list))
    monkeypatch.setattr(frame, "IsActive", lambda: True)


REAL_FOCUS = wx.Window.FindFocus


def let_go(monkeypatch):
    """The focus is where it is again, after ``mark`` or ``in_sessions``."""
    monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(REAL_FOCUS))


def favorites_dialog(frame, monkeypatch, act=lambda dialog: None):
    """Tools, Favorite Messages, with ``act(dialog)`` while it's open. What
    it showed is given back: its rows, name, description and message."""
    from thechatplace.ui import favorites_dialog as module
    seen = {}

    def show(self):
        seen["rows"] = list(self.list.GetStrings())
        seen["about"] = self.favorites.state.description
        seen["message"] = self.message.GetValue()
        act(self)
        seen["after"] = list(self.list.GetStrings())
        return wx.ID_OK if self.chosen else wx.ID_CANCEL
    monkeypatch.setattr(module.FavoriteMessagesDialog, "ShowModal", show)
    frame.on_favorite_messages()
    return seen


def go(dialog):
    dialog.go()


# -- a message ----------------------------------------------------------------


def test_a_message_is_marked_said_once_and_its_row_says_so(frame, env, monkeypatch):
    load(frame, env)
    said = len(env["feedback"])
    mark(frame, monkeypatch, 1)
    assert env["feedback"][said:] == ["Message added to favorites."]
    assert row_name(frame, 1).startswith("Favorite. Claude: Two ways")
    assert not row_name(frame, 0).startswith("Favorite")
    assert frame.chat_list.GetSelection() == 1
    assert [f.text for f in FavoritesStore().messages()] == [CODE]  # kept for the next start
    frame.on_favorite()
    assert env["feedback"][said:] == ["Message added to favorites.",
                                      "Message removed from favorites."]
    assert row_name(frame, 1).startswith("Claude: Two ways")
    assert FavoritesStore().messages() == []


def test_the_row_you_mark_is_not_read_again(frame, env, monkeypatch):
    """What was said told you; the row, which can be a whole long message,
    isn't announced (or re-read by Windows' list) for it."""
    load(frame, env)
    in_messages(frame, monkeypatch)
    frame.chat_rows.focus_on(frame._chat_row_keys[1])
    announced = []
    update = frame.chat_rows.update

    def record(rows, landing=None, *args, **kwargs):
        announced.append(set(kwargs.get("announce") or (args[0] if args else ()) or ()))
        return update(rows, *(() if landing is None else (landing,)), *args, **kwargs)
    monkeypatch.setattr(frame.chat_rows, "update", record)
    frame.on_favorite()
    assert announced and not any(announced)
    # A refresh right after changes nothing about that.
    frame._rebuild_chat_list()
    assert not any(announced)


def test_the_menu_item_is_checked_for_what_you_are_on(frame, env, monkeypatch):
    load(frame, env)
    item = frame.menu_items["favorite"]
    mark(frame, monkeypatch, 1)
    assert item.IsChecked()
    frame.chat_rows.focus_on(frame._chat_row_keys[0])
    frame._sync_favorite_item()  # as a menu opens
    assert not item.IsChecked()
    in_sessions(frame, monkeypatch)
    frame._sync_favorite_item()
    assert not item.IsChecked()
    frame.on_favorite()
    assert item.IsChecked()


def test_only_the_marked_one_of_two_like_messages(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("yes"), assistant_block(text_block("Done."), "m1"),
        user_text("yes"), assistant_block(text_block("Done."), "m2")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 4)
    mark(frame, monkeypatch, 2)
    assert [row_name(frame, i).startswith("Favorite") for i in range(4)] == [
        False, False, True, False]


def test_with_no_message_it_says_so(frame, env, monkeypatch):
    in_messages(frame, monkeypatch)
    frame.on_favorite()
    assert env["feedback"][-1] == "No message selected."
    assert FavoritesStore().messages() == []


def test_favorites_that_cannot_be_saved_say_so_and_change_nothing(frame, env, monkeypatch):
    from thechatplace import favorites
    load(frame, env)

    def fails(*args, **kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(favorites, "atomic_write_json", fails)
    mark(frame, monkeypatch, 1)
    assert "disk full" in env["boxes"][-1]
    assert not frame.menu_items["favorite"].IsChecked()
    assert row_name(frame, 1).startswith("Claude: Two ways")


def test_marked_half_written_it_is_kept_whole(frame, env, monkeypatch):
    load(frame, env)
    half = ChatMessage(ASSISTANT, "Half of", key="live")
    whole = dataclasses.replace(half, text="Half of it, and the rest.")
    monkeypatch.setattr(frame, "_chat_still_writing", lambda: True)
    frame._apply_chat(frame._open_generation, True, [*frame._chat_messages, half], 0, None)
    mark(frame, monkeypatch, 3)
    monkeypatch.setattr(frame, "_chat_still_writing", lambda: False)
    frame._apply_chat(frame._open_generation, True, [*frame._chat_messages[:3], whole], 0, None)
    assert FavoritesStore().messages()[0].text == "Half of it, and the rest."
    assert row_name(frame, 3) == "Favorite. Claude: Half of it, and the rest."


def test_an_older_message_marked_while_the_chat_works_is_not_read_when_it_ends(
        frame, env, monkeypatch):
    load(frame, env)
    writing = [True]
    monkeypatch.setattr(frame, "_chat_still_writing", lambda: writing[0])
    mark(frame, monkeypatch, 1)
    announced = []
    update = frame.chat_rows.update

    def record(rows, landing=None, announce=(), **kwargs):
        announced.append(set(announce))
        return update(rows, landing, announce, **kwargs) if landing is not None else update(rows)
    monkeypatch.setattr(frame.chat_rows, "update", record)
    writing[0] = False
    frame._write_finished_row()
    frame._rebuild_chat_list()
    assert not any(announced)


def test_deleting_a_conversation_leaves_its_favorite_with_the_chat(frame, env, monkeypatch):
    _agent_conversation(frame, env)
    row = next(i for i in range(frame.chat_list.GetCount()) if "Built it." in row_name(frame, i))
    mark(frame, monkeypatch, row)
    in_sessions(frame, monkeypatch)
    select(frame, "Fix 247")
    frame.on_delete_permanently()
    settle(frame)
    seen = favorites_dialog(frame, monkeypatch, go)
    assert "Builder" in seen["rows"][0] and "chat gone" not in seen["rows"][0]
    assert pump(lambda: frame._open is not None and frame._chat_loaded)
    assert frame._open.title == "Builder"
    assert row_name(frame, frame.chat_list.GetSelection()) == "Favorite. Claude: Built it."


@pytest.mark.parametrize("key", [wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE, wx.WXK_BACK])
def test_delete_in_the_list_removes_it(frame, env, monkeypatch, key):
    load(frame, env)
    mark(frame, monkeypatch, 1)

    def act(dialog):
        monkeypatch.setattr(wx.Window, "FindFocus", staticmethod(lambda: dialog.list))
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(key)
        dialog._on_key(event)
    favorites_dialog(frame, monkeypatch, act)
    assert FavoritesStore().messages() == []


# -- a chat -------------------------------------------------------------------


def test_a_chat_is_marked_from_the_session_list_and_stays_where_it_is(frame, env, monkeypatch):
    before = frame._list_keys
    row = select(frame, "Quiet one")
    in_sessions(frame, monkeypatch)
    said = len(env["feedback"])
    frame.on_favorite()
    assert env["feedback"][said:] == ["Quiet one added to favorites."]
    assert frame._list_keys == before and frame.session_list.GetSelection() == row
    assert frame.session_rows.rows[row].text.startswith("Quiet one, favorite, Claude")
    frame.refresh_sessions(force=True)
    settle(frame)
    assert frame.session_rows.rows[row].text.startswith("Quiet one, favorite, Claude")
    frame.on_favorite()
    assert env["feedback"][-1] == "Quiet one removed from favorites."
    assert frame.session_rows.rows[row].text.startswith("Quiet one, Claude")


def test_a_chat_is_marked_from_express(frame, env, monkeypatch, focus):
    replies(env)
    turn_on(frame)
    open_express(frame)
    focus["window"] = frame.chat_list
    row = row_of(frame, "Blocked one")
    frame.on_favorite()
    assert env["feedback"][-1] == "Blocked one added to favorites."
    assert frame._express_selected().title == "Blocked one"
    assert frame.chat_rows.rows[row].text.startswith("Blocked one, favorite")
    assert FavoritesStore().messages() == []


def test_the_filter_shows_only_favorites_and_says_when_the_last_goes(frame, env, monkeypatch):
    from thechatplace import session_filter as sf
    select(frame, "Quiet one")
    in_sessions(frame, monkeypatch)
    frame.on_favorite()
    monkeypatch.setattr(frame, "_current_filter",
                        lambda: sf.DEFAULT.with_cleared(sf.FAVORITE, {"no"}))
    frame._refresh_list_in_place()
    assert [s.split(",")[0] for s in frame.session_list.GetStrings()] == ["Quiet one"]
    emptied = []  # (Express is off)
    report = frame.session_rows.report_empty
    monkeypatch.setattr(frame.session_rows, "report_empty",
                        lambda: emptied.append(list(frame._list_keys)) or report())
    frame.on_favorite()
    assert emptied == [[]]  # with none left (#649)
    assert env["feedback"][-1] == "Quiet one removed from favorites."


def test_with_express_on_the_last_favorite_taken_off_says_why_none_are_listed(
        frame, env, monkeypatch):
    """Express's row is left, and "Express, no chats" was all that was said."""
    from thechatplace import session_filter as sf
    turn_on(frame)
    in_sessions(frame, monkeypatch)
    for title in ("Quiet one", "Blocked one"):
        select(frame, title)
        frame.on_favorite()
    monkeypatch.setattr(frame, "_current_filter",
                        lambda: sf.DEFAULT.with_cleared(sf.FAVORITE, {"no"}))
    frame._refresh_list_in_place()
    assert frame.session_list.GetCount() == 3
    select(frame, "Quiet one")
    frame.on_favorite()
    assert env["feedback"][-1] == "Quiet one removed from favorites."
    select(frame, "Blocked one")
    frame.on_favorite()
    assert env["feedback"][-1].startswith(
        "Blocked one removed from favorites. No chats match favorites. Filter Sessions (")
    assert env["feedback"][-1].endswith("archived and hidden.")


# -- the list of favorite messages ---------------------------------------------


def test_the_list_with_none_says_how_to_add_one(frame, env, monkeypatch):
    def act(dialog):
        assert not any(b.IsEnabled() for b in (dialog.go_btn, dialog.copy_btn, dialog.code_btn,
                                               dialog.remove_btn))
        dialog.go()
        dialog.remove()
        assert dialog.chosen is None
        dialog._on_menu()
    seen = favorites_dialog(frame, monkeypatch, act)
    # A row, so it's read as the dialog opens: JAWS said only "0 items" of an
    # empty list (favorites02).
    assert seen["rows"] == [key_name("No favorite messages yet. On a message in a chat, Ctrl+D "
                                     "adds it.")]
    assert seen["about"] == "" and seen["message"] == ""
    assert env["feedback"][-1] == "No favorite messages."


def test_the_list_reads_each_message_chat_and_who(frame, env, monkeypatch):
    load(frame, env)
    mark(frame, monkeypatch, 1)
    mark(frame, monkeypatch, 0)
    seen = favorites_dialog(frame, monkeypatch)
    assert seen["rows"][0].startswith("Show me. Quiet one, You")  # the last one marked first
    assert seen["rows"][1].startswith("Two ways: Quiet one, Claude")
    assert seen["about"] == "2 messages, the last one marked first"
    assert seen["message"] == "Show me"


def test_enter_goes_to_the_message_in_another_chat(frame, env, monkeypatch):
    load(frame, env)
    mark(frame, monkeypatch, 1)
    select(frame, "Hub probe")
    frame.on_open_session()
    assert pump(lambda: frame._open is not None and frame._open.key == "own:own-1")
    favorites_dialog(frame, monkeypatch, go)
    assert pump(lambda: frame._open.title == "Quiet one" and frame._chat_loaded)
    assert frame.chat_list.GetSelection() == 1
    # Only where it is: the message is read as the focus lands on it.
    assert env["feedback"][-1] == "Message 2 of 3."


def test_the_chat_is_there_before_the_dialog_closes(frame, env, monkeypatch):
    """Closed first, the focus went back to the messages of the chat you came
    from, and JAWS read its message (favorites02)."""
    load(frame, env)
    mark(frame, monkeypatch, 1)
    add_transcript(env, "C:\\G\\Scratch", "own-1", [
        user_text("Another chat"), assistant_block(text_block("Its answer"), "m1")])
    select(frame, "Hub probe")
    frame.on_open_session()
    assert pump(lambda: frame._open.title == "Hub probe" and frame._chat_loaded)
    seen = []
    if sys.platform == "win32":
        # No timer fires in ``pump`` there, with no event loop running. The
        # test below closes a real dialog with the real one.
        monkeypatch.setattr(frame, "_later", lambda ms, call, *args: wx.CallAfter(call, *args))

    def act(dialog):
        said = len(env["feedback"])
        dialog.go()
        # At once: nothing of the chat you came from is left to go back to.
        assert frame._open.title == "Quiet one" and frame.chat_list.GetCount() == 0
        dialog.go()  # Enter again, while it's on its way: nothing more
        assert pump(lambda: dialog.GetReturnCode() == wx.ID_OK)  # it has closed itself
        seen.append((frame.chat_list.GetSelection(), frame.chat_list.GetCount()))
        assert not any("Message 2 of 3" in text for text in env["feedback"][said:])
    favorites_dialog(frame, monkeypatch, act)
    assert seen == [(1, 3)]
    assert env["feedback"][-1] == "Message 2 of 3."
    assert not frame._messages_on_return and frame._when_arrived is None


def test_escape_while_the_chat_loads_leaves_you_in_it_as_it_loads(frame, env, monkeypatch):
    load(frame, env)
    mark(frame, monkeypatch, 1)
    frame.unload_session()
    favorites_dialog(frame, monkeypatch, go)  # closed before the chat is read
    assert frame._open.title == "Quiet one" and not frame._favorites_up
    assert pump(lambda: frame._chat_loaded)
    assert frame.chat_list.GetSelection() == 1
    assert env["feedback"][-1] == "Message 2 of 3."


@pytest.mark.skipif(sys.platform != "win32", reason="real keys, as Windows queues them")
@pytest.mark.parametrize("escape", [True, False])
def test_escape_pressed_while_the_window_is_busy_closes_the_dialog_only(frame, env, monkeypatch,
                                                                        escape):
    """A very long chat takes seconds to go in. Escape pressed then came to
    the messages, once the dialog had closed, and went on to the session list,
    so the favorite was never read (0.6.9 bld10, JAWS, 9 of 9). With no
    key, the dialog closes by itself."""
    from test_ui_shift_enter import shown
    load(frame, env)
    mark(frame, monkeypatch, 1)
    let_go(monkeypatch)
    frame.unload_session()
    shown(frame)
    frame.focus_sessions()
    real, late = frame._chat_has_arrived, []

    def arrived():
        if frame._when_arrived is not None and escape:
            wx.UIActionSimulator().Char(wx.WXK_ESCAPE)  # waits: nothing takes it until this is over
        real()
    monkeypatch.setattr(frame, "_chat_has_arrived", arrived)
    from thechatplace.ui import favorites_dialog as module

    def give_up():
        for window in wx.GetTopLevelWindows():
            if isinstance(window, module.FavoriteMessagesDialog) and window.IsModal():
                late.append(True)
                window.EndModal(wx.ID_CANCEL)
    made = module.FavoriteMessagesDialog.ShowModal

    def show(self):
        wx.CallLater(400, self.go)
        return made(self)
    monkeypatch.setattr(module.FavoriteMessagesDialog, "ShowModal", show)
    guard = wx.CallLater(10000, give_up)
    try:
        frame.on_favorite_messages()
    finally:
        guard.Stop()
    assert not late, "nothing closed it"
    assert pump(lambda: wx.Window.FindFocus() is frame.chat_list)
    pump(lambda: False, timeout=0.5)
    assert wx.Window.FindFocus() is frame.chat_list
    assert frame.chat_list.GetSelection() == 1


def test_enter_goes_to_it_in_the_open_chat_though_others_came_before(frame, env, monkeypatch):
    load(frame, env)
    mark(frame, monkeypatch, 1)
    frame.chat_rows.focus_on(frame._chat_row_keys[2])
    favorites_dialog(frame, monkeypatch, go)
    assert frame.chat_list.GetSelection() == 1
    assert env["feedback"][-1] == "Message 2 of 3."


def test_a_message_far_up_a_long_chat(frame, env, monkeypatch):
    records = [user_text("The one to keep")]
    for i in range(600):
        records += [assistant_block(text_block(f"Reply {i}"), f"m{i}"), user_text(f"More {i}")]
    add_transcript(env, "C:\\G\\Repo", "cli-a", records)
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and len(frame._chat_messages) == 1201)
    mark(frame, monkeypatch, 0)
    frame.unload_session()
    favorites_dialog(frame, monkeypatch, go)
    assert pump(lambda: frame._open is not None and frame._chat_loaded)
    assert frame.chat_list.GetSelection() == 0
    assert env["feedback"][-1] == "Message 1 of 1201."


def test_copy_and_copy_a_code_block_are_exact(frame, env, monkeypatch):
    load(frame, env)
    mark(frame, monkeypatch, 1)
    asked = []
    monkeypatch.setattr(frame, "_choose",
                        lambda title, prompt, choices: asked.append(choices) or 1)

    def act(dialog):
        dialog.copy()
        dialog.copy_code()
    favorites_dialog(frame, monkeypatch, act)
    assert env["copied"] == [CODE, "echo hi\n  echo there"]
    assert len(asked) == 1 and len(asked[0]) == 2
    assert env["feedback"][-2] == "Message copied." and env["feedback"][-1].startswith("Copied ")


def test_a_message_with_no_code_has_no_block_to_copy(frame, env, monkeypatch):
    load(frame, env)
    mark(frame, monkeypatch, 0)

    def act(dialog):
        assert not dialog.code_btn.IsEnabled()
        menu = dialog.menu()
        items = {i.GetItemLabelText(): i.IsEnabled() for i in menu.GetMenuItems()}
        menu.Destroy()
        assert items == {"Go to Message": True, "Copy Message": True,
                         "Copy Code Block...": False, "Remove from Favorites": True}
    favorites_dialog(frame, monkeypatch, act)


def test_remove_from_the_list(frame, env, monkeypatch):
    load(frame, env)
    mark(frame, monkeypatch, 0)
    mark(frame, monkeypatch, 1)

    def act(dialog):
        dialog.remove()
        assert env["feedback"][-1] == "Removed from favorites. 1 left."
        assert dialog.message.GetValue() == "Show me"  # the one that's left
        dialog.remove()
        assert env["feedback"][-1] == "Removed from favorites. None left."
        assert not dialog.go_btn.IsEnabled()
    seen = favorites_dialog(frame, monkeypatch, act)
    assert len(seen["rows"]) == 2
    assert len(seen["after"]) == 1 and seen["after"][0].startswith("No favorite messages yet.")
    assert not env["boxes"]  # nothing's lost: the chat still has them
    assert not any(row_name(frame, i).startswith("Favorite") for i in range(3))


# -- archived, hidden, deleted and gone ----------------------------------------


def test_a_hidden_chats_message_opens_without_bringing_it_back(frame, env, monkeypatch):
    load(frame, env)
    mark(frame, monkeypatch, 1)
    in_sessions(frame, monkeypatch)
    select(frame, "Quiet one")
    key = frame._selected_session().key
    frame.on_hide()
    settle(frame)
    frame.unload_session()
    assert key not in frame._list_keys
    seen = favorites_dialog(frame, monkeypatch, go)
    assert "chat gone" not in seen["rows"][0]
    assert pump(lambda: frame._open is not None and frame._open.key == key and frame._chat_loaded)
    assert frame.chat_list.GetSelection() == 1
    assert key in frame.hidden and key not in frame._list_keys


def test_an_archived_chats_message_opens(frame, env, monkeypatch):
    load(frame, env)
    mark(frame, monkeypatch, 1)
    frame.unload_session()
    add_desktop(env, "local_a", "cli-a", "Quiet one", isArchived=True)
    frame.refresh_sessions(force=True)
    settle(frame)
    favorites_dialog(frame, monkeypatch, go)
    assert pump(lambda: frame._open is not None and frame._chat_loaded)
    assert frame._open.title == "Quiet one" and frame.chat_list.GetSelection() == 1


def _marked_own(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Scratch", "own-1", [
        user_text("Probe it"), assistant_block(text_block(CODE), "m1")])
    select(frame, "Hub probe")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    mark(frame, monkeypatch, 1)


def test_deleting_a_chat_says_its_favorites_stay_and_keeps_them(frame, env, monkeypatch):
    _marked_own(frame, env, monkeypatch)
    in_sessions(frame, monkeypatch)
    select(frame, "Hub probe")
    frame.on_favorite()
    own = frame._selected_session()
    frame.on_delete_permanently()  # MessageBox stub answers Yes
    assert "favorite message stays in Tools, Favorite Messages" in env["boxes"][-1]
    settle(frame)
    assert frame.store.get("own-1") is None
    assert not frame.favorites.has_chat(own)
    env["boxes"].clear()

    def act(dialog):
        dialog.go()
        assert dialog.chosen is None
        assert env["feedback"][-1] == ("Hub probe is gone. The message is kept here to read "
                                       "and copy.")
        dialog.copy()
        assert env["copied"] == [CODE]
        dialog.remove()  # the only copy: it asks
    seen = favorites_dialog(frame, monkeypatch, act)
    assert seen["rows"][0].endswith("chat gone")
    assert len(env["boxes"]) == 1 and "can't be brought back" in env["boxes"][0]
    assert FavoritesStore().messages() == []


def test_deleting_a_chat_with_no_favorites_says_nothing_of_them(frame, env):
    add_transcript(env, "C:\\G\\Scratch", "own-1", [user_text("hi")])
    select(frame, "Hub probe")
    frame.on_delete_permanently()
    assert "favorite" not in env["boxes"][-1].lower()


def test_a_message_whose_transcript_is_gone_is_still_there_to_copy(frame, env, monkeypatch):
    load(frame, env)
    mark(frame, monkeypatch, 1)
    path = frame._open.transcript_path()
    frame.unload_session()
    path.unlink()

    def act(dialog):
        dialog.go()
        assert dialog.chosen is None
        assert env["feedback"][-1].startswith("The messages of Quiet one are gone from this ")
        dialog.copy()
        assert not env["boxes"]
        dialog.remove()  # the only copy, though its chat is still listed: it asks
    favorites_dialog(frame, monkeypatch, act)
    assert env["copied"] == [CODE]
    assert len(env["boxes"]) == 1 and "can't be brought back" in env["boxes"][0]


def test_a_message_no_longer_in_its_chat_says_so(frame, env, monkeypatch):
    load(frame, env)
    mark(frame, monkeypatch, 1)
    frame.unload_session()
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Something else"), assistant_block(text_block("Another answer."), "m9")])
    favorites_dialog(frame, monkeypatch, go)
    assert pump(lambda: frame._open is not None and frame._chat_loaded)
    assert pump(lambda: "Your favorite message isn't in this chat any more" in env["feedback"][-1])
    assert len(FavoritesStore().messages()) == 1


# -- an agent conversation ----------------------------------------------------


def test_a_message_in_an_agent_conversation(frame, env, monkeypatch):
    _agent_conversation(frame, env)
    row = next(i for i in range(frame.chat_list.GetCount()) if "Built it." in row_name(frame, i))
    mark(frame, monkeypatch, row)
    assert row_name(frame, row) == "Favorite. Claude 1: Built it."
    frame.unload_session()
    favorites_dialog(frame, monkeypatch, go)
    assert pump(lambda: frame._open is not None and frame._chat_loaded)
    assert frame._open.provider == "agents" and frame.chat_list.GetSelection() == row


def test_a_chat_that_joined_a_conversation_keeps_its_favorite(frame, env, monkeypatch):
    """Marked in the chat itself, then read in the conversation it joined."""
    _marked_own(frame, env, monkeypatch)
    frame.unload_session()
    _agent_conversation(frame, env)
    row = next(i for i in range(frame.chat_list.GetCount()) if "Two ways" in row_name(frame, i))
    assert row_name(frame, row).startswith("Favorite. Claude 2: Two ways")
    frame.unload_session()
    favorites_dialog(frame, monkeypatch, go)
    assert pump(lambda: frame._open is not None and frame._chat_loaded)
    assert frame.chat_list.GetSelection() == row


# -- a backup restored ---------------------------------------------------------


def test_a_restored_backup_adds_its_favorites(frame, env, monkeypatch):
    from types import SimpleNamespace
    load(frame, env)
    mark(frame, monkeypatch, 1)
    kept = FavoritesStore().messages()
    frame.on_favorite()  # taken back since the backup
    outcome = SimpleNamespace(groups={}, hidden=[],
                              favorite_chats=[FavoriteChat(frame._open.key)],
                              favorite_messages=[(f, f) for f in kept])
    frame._apply_restored_metadata(outcome)
    assert outcome.favorites_added == 1
    assert frame.favorites.has_chat(frame._open)
    assert [f.text for f in FavoritesStore().messages()] == [CODE]


# -- topics (#780) ---------------------------------------------------------------


def test_a_favorite_in_an_earlier_topic(frame, env, monkeypatch):
    """Marked, kept through a new topic, listed, gone to from another chat,
    and still there once its topic is an earlier one."""
    folder = topics.chat(frame, env)
    mark(frame, monkeypatch, 1)
    assert row_name(frame, 1) == "Favorite. Claude: First answer."
    let_go(monkeypatch)
    topics.second_topic(frame, env, folder)
    # A row for each topic now, so it's one further down.
    assert row_name(frame, 2) == "Favorite. Claude: First answer."
    assert [i for i in range(6) if row_name(frame, i).startswith("Favorite")] == [2]
    mark(frame, monkeypatch, 5)
    assert row_name(frame, 5) == "Favorite. Claude: Second answer."
    first, second = sorted(FavoritesStore().messages(), key=lambda m: m.text)
    assert first.session_id == "own-t" and second.session_id == frame._open.cli_session_id
    let_go(monkeypatch)
    topics.open_other(frame, "Quiet one")
    assert pump(lambda: frame._open.title == "Quiet one" and frame._chat_loaded)

    def act(dialog):
        dialog.list.SetSelection(1)
        dialog.go()
    seen = favorites_dialog(frame, monkeypatch, act)
    assert [row.split(",")[0] for row in seen["rows"]] == ["Second answer. Support",
                                                           "First answer. Support"]
    assert pump(lambda: frame._open.title == "Support" and frame._chat_loaded)
    assert frame.chat_list.GetSelection() == 2
    assert env["feedback"][-1] == "Message 3 of 6."


def test_the_row_a_topic_starts_with_is_no_favorite(frame, env, monkeypatch):
    folder = topics.chat(frame, env)
    topics.second_topic(frame, env, folder)
    mark(frame, monkeypatch, 3)
    assert env["feedback"][-1] == ("This is where a topic starts, not a message, so it can't be a "
                                   "favorite.")
    assert FavoritesStore().messages() == []


def test_a_chat_stays_a_favorite_through_a_new_topic(frame, env, monkeypatch):
    folder = topics.chat(frame, env)
    in_sessions(frame, monkeypatch)
    frame.on_favorite()
    assert env["feedback"][-1] == "Support added to favorites."
    let_go(monkeypatch)
    topics.second_topic(frame, env, folder)
    row = next(r.text for r in frame.session_rows.rows if r.text.startswith("Support"))
    assert row.startswith("Support, favorite")


def test_a_favorite_can_be_gone_to_while_the_new_topic_is_empty(frame, env, monkeypatch):
    """The current topic has no transcript before its first message: the
    chat's messages aren't gone for that."""
    topics.chat(frame, env)
    mark(frame, monkeypatch, 1)
    let_go(monkeypatch)
    topics.new_topic(frame)
    topics.open_other(frame, "Quiet one")
    assert pump(lambda: frame._open.title == "Quiet one" and frame._chat_loaded)
    [favorite] = frame.favorites.messages()
    assert frame._favorite_problem(favorite) == ""
    favorites_dialog(frame, monkeypatch, go)
    assert pump(lambda: frame._open.title == "Support" and frame._chat_loaded)
    assert row_name(frame, frame.chat_list.GetSelection()) == "Favorite. Claude: First answer."


def test_claude_choosing_another_id_keeps_the_topics_favorites(frame, env, monkeypatch):
    folder = topics.chat(frame, env)
    mark(frame, monkeypatch, 1)
    let_go(monkeypatch)
    current = topics.second_topic(frame, env, folder)
    mark(frame, monkeypatch, 5)
    frame.favorites.rename_id("own:own-t", "own:own-t", current, "other")
    assert {m.text: m.session_id for m in FavoritesStore().messages()} == {
        "First answer": "own-t", "Second answer": "other"}


def test_exporting_a_topic_with_a_favorite_in_it(frame, env, monkeypatch):
    folder = topics.chat(frame, env)
    mark(frame, monkeypatch, 1)
    let_go(monkeypatch)
    topics.second_topic(frame, env, folder)
    exported = []
    monkeypatch.setattr(frame, "on_export", exported.append)
    frame.chat_list.SetSelection(2)
    frame.on_export_topic()
    [(title, messages)] = exported
    assert title == "Support, topic 1"
    assert [m.text for m in messages[1:]] == ["First question", "First answer"]


def test_a_renamed_chat_has_its_new_name_in_the_list_of_favorites(frame, env, monkeypatch):
    load(frame, env)
    mark(frame, monkeypatch, 1)
    let_go(monkeypatch)
    frame.rename_session(frame._open, "Commands")
    seen = favorites_dialog(frame, monkeypatch)
    assert "Commands, Claude" in seen["rows"][0]


def test_a_favorite_whose_topic_is_gone_says_which(frame, env, monkeypatch):
    folder = topics.chat(frame, env)
    mark(frame, monkeypatch, 1)
    let_go(monkeypatch)
    topics.second_topic(frame, env, folder)
    topics.open_other(frame, "Quiet one")
    assert pump(lambda: frame._open.title == "Quiet one" and frame._chat_loaded)
    [favorite] = frame.favorites.messages()
    with monkeypatch.context() as patch:
        patch.setattr(frame.sessions, "has_history", lambda part: part.cli_session_id != "own-t")
        assert frame._favorite_problem(favorite) == TOPIC_GONE
    assert frame._favorite_problem(favorite) == ""


def test_a_favorite_whose_topic_the_chat_no_longer_has(frame, env, monkeypatch):
    """With the chat open too: Remove then asks first, as for any that's the only copy."""
    folder = topics.chat(frame, env)
    mark(frame, monkeypatch, 1)
    let_go(monkeypatch)
    topics.second_topic(frame, env, folder)
    [favorite] = frame.favorites.messages()
    assert frame._favorite_problem(favorite) == ""
    gone = dataclasses.replace(favorite, topic="another")
    assert frame._favorite_problem(gone) == TOPIC_GONE


def test_a_favorite_whose_topic_you_deleted_says_so(frame, env, monkeypatch):
    folder = topics.chat(frame, env)
    mark(frame, monkeypatch, 1)
    let_go(monkeypatch)
    topics.second_topic(frame, env, folder)
    asked = []
    monkeypatch.setattr(wx, "MessageBox", lambda text, *a, **k: asked.append(text) or wx.YES)
    frame.chat_list.SetSelection(0)
    frame.on_delete_topic()
    assert "Its favorite message stays in Tools, Favorite Messages." in asked[0]
    [favorite] = frame.favorites.messages()
    assert frame._favorite_problem(favorite) == (
        "The topic this message was in is gone from this computer. The message is kept here to "
        "read and copy.")
    [row] = frame._favorite_rows()
    assert row.text.endswith("topic gone")


def test_a_favorite_hidden_with_tool_activity_says_what_shows_it(frame, env, monkeypatch):
    add_transcript(env, "C:\\G\\Repo", "cli-a", [
        user_text("Look"), assistant_block(tool_use_block("Bash", {"command": "ls"}, "t1"), "m1"),
        user_text("Thanks")])
    select(frame, "Quiet one")
    frame.on_open_session()
    assert pump(lambda: frame._chat_loaded and frame.chat_list.GetCount() == 2)
    tool = next(m for m in frame._chat_messages if m.is_activity)
    frame.favorites.add(message_favorite(frame._open, frame._chat_messages, tool))
    favorites_dialog(frame, monkeypatch, go)
    assert env["feedback"][-1] == ("Your favorite message is hidden, as it's tool activity. "
                                   f"{key_name('Ctrl+T')} shows it.")
