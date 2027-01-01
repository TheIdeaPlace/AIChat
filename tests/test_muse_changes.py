"""Changed files and commands in a Muse Code chat (#701), from records shaped
as installed Muse Code 1.4.24 writes them (checked natively 2026-12-03).
Synthetic only; no Muse Code runs."""
import json
import os

import pytest

from thechatplace.providers.muse import transcript_from_muse
from thechatplace.providers.muse_changes import command, file_edit

FOLDER = os.path.abspath("synthetic-work")
NATIVE = "019a84c2-a1f0-7e3b-9c1e-0000000000aa"


def call(tool, args, output, status="completed", ident="t1", turn="turn-1", kind="toolCall"):
    item = {"kind": kind, "itemId": ident, "turnId": turn, "revision": 1, "status": status,
            "args": json.dumps(args), "visibleOutput": output}
    if kind == "toolCall":
        item["tool"] = tool
    return item


EDIT_RESULT = "edited\nchanged lines: line 2\n--- original\n+++ updated\n@@\n-beta\n+gamma\n"


def test_an_edit_uses_muses_own_diff_and_line():
    edit = file_edit(call("edit_file", {"path": "notes.txt", "find": "beta", "replace": "gamma"},
                          EDIT_RESULT), 3, FOLDER)
    assert edit.path == os.path.join(FOLDER, "notes.txt") and edit.tool == "edit_file"
    assert edit.turn == 3 and not edit.created
    assert len(edit.hunks) == 1 and edit.hunks[0].lines == ["-beta", "+gamma"]
    assert edit.hunks[0].old_start == edit.hunks[0].new_start == 2
    assert (edit.added, edit.removed) == (1, 1)


def test_an_edit_without_muses_diff_is_worked_out_from_find_and_replace():
    edit = file_edit(call("edit_file", {"path": "a.py", "find": "x = 1\ny = 2", "replace": "x = 1\ny = 3"},
                          "edited"), 1, FOLDER)
    assert (edit.added, edit.removed) == (1, 1)


def test_a_write_is_its_content_added_at_the_full_path_muse_reports():
    wrote = "wrote 11 bytes to \\\\?\\" + os.path.join(FOLDER, "sub", "new.txt")
    edit = file_edit(call("write_file", {"path": "new.txt", "content": "alpha\nbeta\n"}, wrote),
                     1, FOLDER)
    assert edit.path == os.path.join(FOLDER, "sub", "new.txt")  # the long-path prefix gone
    assert edit.added == 2 and edit.removed == 0
    assert not edit.created  # Muse Code doesn't say whether it was new


@pytest.mark.parametrize("status", ["failed", "rejected", "inProgress"])
def test_only_a_completed_edit_changed_a_file(status):
    assert file_edit(call("edit_file", {"path": "a.txt", "find": "a", "replace": "b"},
                          "", status=status), 1, FOLDER) is None


def test_reading_and_searching_change_nothing():
    assert file_edit(call("read_file", {"path": "a.txt"}, "text"), 1, FOLDER) is None
    assert command(call("read_file", {"path": "a.txt"}, "text"), 1, "", "k") is None


def test_a_powershell_command_with_its_output_and_exit_code():
    output = json.dumps({"command": "Get-Item x", "description": "Look for x", "exit_code": 1,
                         "output": "Cannot find path", "terminal_status": "failed"})
    ran = command(call("powershell", {"command": "Get-Item x", "description": "Look for x"},
                       output, status="failed"), 2, "2026-12-03T10:00:00Z", "muse:c:t1")
    assert (ran.command, ran.description, ran.output) == ("Get-Item x", "Look for x", "Cannot find path")
    assert ran.failed and ran.finished and ran.turn == 2 and ran.key == "muse:c:t1"
    ok = json.dumps({"exit_code": 0, "output": "fine", "terminal_status": "completed"})
    assert not command(call("powershell", {"command": "dir"}, ok), 1, "", "k").failed


def test_a_command_still_running_and_one_you_ran_yourself():
    running = command(call("powershell", {"command": "pytest"}, "", status="inProgress"), 1, "", "k")
    assert not running.finished and not running.failed
    mine = {"kind": "userShell", "itemId": "u", "revision": 1, "status": "completed",
            "commandText": "git status", "visibleOutput": "clean"}
    assert command(mine, 1, "", "k").command == "git status"


def test_the_history_reader_lists_them_in_their_turns():
    items = [
        {"kind": "userMessage", "itemId": "u1", "turnId": "a", "revision": 1, "status": "completed",
         "text": "Make notes."},
        call("edit_file", {"path": "notes.txt", "find": "beta", "replace": "gamma"}, EDIT_RESULT,
             ident="e1", turn="a"),
        {"kind": "userMessage", "itemId": "u2", "turnId": "b", "revision": 1, "status": "completed",
         "text": "Check it."},
        call("powershell", {"command": "Get-Content notes.txt"},
             json.dumps({"exit_code": 0, "output": "alpha", "terminal_status": "completed"}),
             ident="c1", turn="b")]
    result = {"session": {"sessionId": NATIVE, "workspaceRoot": FOLDER}, "viewCursor": "v:1",
              "history": {"mode": "inline", "snapshot": None, "items": items}}
    transcript = transcript_from_muse(result, NATIVE)
    assert [(e.path, e.turn) for e in transcript.edits] == [(os.path.join(FOLDER, "notes.txt"), 1)]
    assert [(c.command, c.turn, c.key) for c in transcript.commands] == [
        ("Get-Content notes.txt", 2, f"muse:{NATIVE}:c1")]
    # The conversation itself is as it was: the tool calls are still messages.
    assert any(m.key == f"muse:{NATIVE}:e1" for m in transcript.messages)
