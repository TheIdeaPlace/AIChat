"""Changed files and commands in a Muse Code chat (#701), for Changed Files
(Ctrl+Shift+D) and Lists' Files and Commands tabs.

From Muse Code's own history, so chats started anywhere have them, as Claude's,
Codex's and Copilot's do. Shapes as installed Muse Code 1.4.24 records them
(checked natively on 2026-12-03):

- ``edit_file``: args ``{path, find, replace}``, the path relative to the
  chat's folder; its result says ``edited``, then ``changed lines: line 2``
  and a diff (``@@``, then ``-beta`` / ``+gamma``) with no line numbers in its
  header. The diff and that line are used when they're there.
- ``write_file``: args ``{path, content}``; its result is ``wrote N bytes to
  <full path>`` whether it created the file or replaced it, so a write is
  listed as its content added, not as created, as Claude's Write is without
  a result.
- ``powershell`` (a shell): args ``{command, description}``; its result is
  JSON with ``output``, ``exit_code`` and ``terminal_status``.

Only a call Muse Code marks ``completed`` changed a file. No delete or rename
tool was seen: files changed by a command aren't listed, as for Claude.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import replace
from typing import Optional

from ..changes import FileEdit, Hunk, edit_from_tool
from ..transcript import ToolCommand

EDIT_TOOLS = ("edit_file", "write_file")
#: Muse Code's shell tools; PowerShell on Windows (1.4.24).
SHELL_TOOLS = ("powershell", "bash", "shell", "sh", "zsh", "cmd")
_WROTE = re.compile(r"^wrote \d+ bytes to (.+)$", re.IGNORECASE)
_CHANGED_LINE = re.compile(r"^changed lines?: lines? (\d+)", re.IGNORECASE | re.MULTILINE)


def _args(item) -> dict:
    try:
        args = json.loads(item.get("args") or "{}")
    except (TypeError, ValueError):
        return {}
    return args if isinstance(args, dict) else {}


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def _full_path(path: str, cwd: str) -> str:
    """A path as Muse Code gave it, made whole against the chat's folder."""
    if path.startswith("\\\\?\\"):
        path = path[4:]  # Windows' long-path prefix, in write_file's result
    if not os.path.isabs(path) and cwd:
        path = os.path.join(cwd, path)
    return os.path.normpath(path)


def _own_diff(result: str) -> list:
    """The hunk of edit_file's own diff, numbered from its "changed lines"
    line; [] when it has none to read."""
    lines = result.replace("\r\n", "\n").split("\n")
    if "@@" not in lines:
        return []
    body = []
    for line in lines[lines.index("@@") + 1:]:
        if line[:1] in (" ", "-", "+"):
            body.append(line)
        elif line:
            break
    if not any(line[:1] in ("-", "+") for line in body):
        return []
    found = _CHANGED_LINE.search(result)
    start = int(found.group(1)) if found else 0
    return [Hunk(start, start, body)]


def file_edit(item, turn: int, cwd: str) -> Optional[FileEdit]:
    """The file a completed edit_file or write_file changed, or None."""
    tool = _text(item.get("tool"))
    if tool not in EDIT_TOOLS or item.get("status") != "completed":
        return None
    args = _args(item)
    path = _text(args.get("path"))
    if not path:
        return None
    result = _text(item.get("visibleOutput"))
    if tool == "write_file":
        wrote = _WROTE.match(result.strip())
        full = _full_path(wrote.group(1) if wrote else path, cwd)
        edit = edit_from_tool("Write", {"file_path": full, "content": _text(args.get("content"))},
                              None, turn)
    else:
        full = _full_path(path, cwd)
        edit = edit_from_tool("Edit", {"file_path": full, "old_string": _text(args.get("find")),
                                       "new_string": _text(args.get("replace"))}, None, turn)
        own = _own_diff(result)
        if edit is not None and own:
            edit.hunks = own
    return replace(edit, tool=tool) if edit is not None else None


def command(item, turn: int, timestamp: str, key: str) -> Optional[ToolCommand]:
    """A shell command Muse Code ran, or you ran in it, or None."""
    kind, tool = item.get("kind"), _text(item.get("tool"))
    status = _text(item.get("status"))
    if kind == "userShell":
        text, description, output, exit_code = _text(item.get("commandText")), "", \
            _text(item.get("visibleOutput")), None
    elif kind == "toolCall" and tool in SHELL_TOOLS:
        args = _args(item)
        text, description = _text(args.get("command")), _text(args.get("description"))
        raw = _text(item.get("visibleOutput"))
        try:
            parsed = json.loads(raw) if raw else {}
        except ValueError:
            parsed = {}
        if isinstance(parsed, dict) and parsed:
            output = _text(parsed.get("output"))
            exit_code = parsed.get("exit_code")
        else:
            output, exit_code = raw, None
    else:
        return None
    if not text.strip():
        return None
    failed = (status in ("failed", "rejected")
              or (type(exit_code) is int and exit_code != 0))
    return ToolCommand(text, description, output, failed=failed,
                       finished=status != "inProgress", turn=turn, timestamp=timestamp, key=key)
