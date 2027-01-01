"""What Tools, Lists shows (#279): one dialog listing each kind of thing in a
chat (code blocks, links, changed files, commands, decisions, and Claude's
task list, #231, and the subagents Claude handed work to, #468), for the
selected message or the whole chat.

Each kind is a list of ``ListItem``: the line the list reads, the text to read
in full below it, and what Copy copies. Building them needs no window, so it's
all tested without one; ``ui.dialogs.ListsDialog`` shows them.

"This message" means the selected message itself for code blocks and links,
which live in a message's text, and the selected message's turn (your message
and everything up to your next one) for files, commands, decisions, tasks and
subagents, which happen around it. A task belongs to the turns it was added or last
changed in.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, List, Optional, Sequence

from theideaplace_appkit.difftext import DEFAULT as DEFAULT_MARKS

from . import tasklist
from .announce import first_spoken_line
from .tasklist import TaskStep
from .changes import FileEdit, by_file, file_text
from .codeblocks import find_code_blocks
from .message_links import FoundLink, find_links
from .local_files import local_path
from .subagents import Subagent
from .transcript import ANSWER, QUESTION, ChatMessage, ToolCommand

CODE = "code"
LINKS = "links"
FILES = "files"
COMMANDS = "commands"
DECISIONS = "decisions"
APPROVALS = "approvals"
TASKS = "tasks"
SUBAGENTS = "subagents"

#: The kinds, in order: (id, tab title, the noun a count uses).
CATEGORIES = (
    (CODE, "Code Blocks", "code blocks"),
    (LINKS, "Links", "links"),
    (FILES, "Changed Files", "files"),
    (COMMANDS, "Commands", "commands"),
    (DECISIONS, "Decisions", "decisions"),
    (TASKS, "Tasks", "tasks"),
    (SUBAGENTS, "Subagents", "subagents"),
    # Last, so Ctrl+1 to Ctrl+7 keep the kinds they had (#564). "Auto": it
    # lists only what was decided for you, not what you answered (#596).
    (APPROVALS, "Auto Approvals", "auto approvals"),
)
#: The kinds whose "this message" is the selected message's turn.
TURN_KINDS = frozenset({FILES, COMMANDS, DECISIONS, TASKS, SUBAGENTS})
CATEGORY_IDS = tuple(c[0] for c in CATEGORIES)
TITLES = {c[0]: c[1] for c in CATEGORIES}
NOUNS = {c[0]: c[2] for c in CATEGORIES}

SCOPE_MESSAGE = "message"
SCOPE_CHAT = "chat"
#: The kinds that are in a message itself, so one message alone (Express's
#: latest reply, #971) has them. The rest come from the chat's history.
IN_ONE_MESSAGE = (CODE, LINKS)
#: The scope choice's wording, in order.
SCOPES = ((SCOPE_MESSAGE, "This message"), (SCOPE_CHAT, "The whole chat"))


@dataclass
class ListItem:
    #: The line the list shows and reads: what it is, then where it's from.
    row: str
    #: The full text, read by line in the box below the list.
    detail: str
    #: What Copy puts on the clipboard, and how the feedback names it.
    copy_text: str = ""
    copy_what: str = ""
    #: The detail box's name for a screen reader ("Code block, Python, 14 lines").
    detail_name: str = ""
    #: Links only: the link Open opens.
    link: Optional[FoundLink] = None
    #: Subagents only (#468): the one Read Conversation opens.
    subagent: Optional[Subagent] = None

    def matches(self, typed: str) -> bool:
        """Every typed word appears in the row or the full text."""
        haystack = f"{self.row}\n{self.detail}".lower()
        return all(word in haystack for word in typed.lower().split())


def _ago(index: int, newest: int) -> str:
    ago = newest - index
    if ago <= 0:
        return "the latest message"
    return "1 message ago" if ago == 1 else f"{ago} messages ago"


def _first_line(text: str, limit: int = 100) -> str:
    line = next((part.strip() for part in text.splitlines() if part.strip()), "")
    return line if len(line) <= limit else line[: limit - 1] + "…"


# -- code blocks ---------------------------------------------------------------


def code_items(messages: Sequence[ChatMessage], selected: Optional[ChatMessage],
               scope: str, cwd: str = "") -> List[ListItem]:
    newest = len(messages) - 1
    if scope == SCOPE_MESSAGE:
        # The selected message even when it isn't among them (a queued one).
        index = next((i for i, m in enumerate(messages) if m is selected), newest)
        chosen = [(index, selected)] if selected is not None else []
    else:
        chosen = list(enumerate(messages))
    items: List[ListItem] = []
    # Newest first across the chat, as Links does; in the message's own
    # order within one message.
    for index, message in (chosen if scope == SCOPE_MESSAGE else reversed(chosen)):
        for block in find_code_blocks(message.text or ""):
            row = block.row()
            path = local_path(block.code.strip(), cwd) if block.lines == 1 else ''
            link = FoundLink(path, '', message.label, newest - index, True) if path else None
            if link:
                row += '. file' + (f'. {link.why_not()}' if link.why_not() else '')
            if scope == SCOPE_CHAT:
                row = f"{row}. {message.label}, {_ago(index, newest)}"
            items.append(ListItem(row=row, detail=block.code, copy_text=block.code,
                                  copy_what=block.describe(), detail_name=block.describe(),
                                  link=link))
    return items


# -- links ---------------------------------------------------------------------


def link_items(messages: Sequence[ChatMessage], selected: Optional[ChatMessage],
               scope: str, cwd: str = "") -> List[ListItem]:
    if scope == SCOPE_MESSAGE:
        if selected is None:
            return []
        index = next((i for i, m in enumerate(messages) if m is selected), len(messages) - 1)
        found = find_links([selected], cwd)
        for link in found:
            link.ago = len(messages) - 1 - index
    else:
        found = find_links(messages, cwd)
    return [ListItem(row=link.row(),
                     detail="\n".join(part for part in (link.words, link.url, link.why_not()) if part),
                     copy_text=link.url, copy_what=link.address,
                     detail_name=f"Link, {link.address}", link=link)
            for link in found]


# -- changed files -------------------------------------------------------------


def file_items(edits: Iterable[FileEdit], turn: Optional[int],
               describe: Callable, marks: str = DEFAULT_MARKS) -> List[ListItem]:
    chosen = [e for e in edits if turn is None or e.turn == turn]
    return [ListItem(row=describe(changes), detail=file_text(changes, marks),
                     copy_text=changes.path, copy_what="the file's path",
                     detail_name=f"Changes to {changes.path}")
            for changes in by_file(chosen)]


# -- commands ------------------------------------------------------------------


def command_items(commands: Iterable[ToolCommand], turn: Optional[int]) -> List[ListItem]:
    chosen = [c for c in commands if turn is None or c.turn == turn]
    items: List[ListItem] = []
    for command in reversed(chosen):  # newest first
        what = command.description or _first_line(command.command)
        state = ("failed" if command.failed else "done") if command.finished else "no result yet"
        row = f"{what}. {state}"
        parts = []
        if command.description:
            parts.append(command.description)
        parts.append(f"Command:\n{command.command}")
        if command.finished:
            parts.append(("Failed. Output:\n" if command.failed else "Output:\n")
                         + (command.output or "(no output)"))
        else:
            parts.append("No result yet.")
        items.append(ListItem(row=row, detail="\n\n".join(parts), copy_text=command.command,
                              copy_what="the command", detail_name=f"Command: {what}"))
    return items


# -- decisions -----------------------------------------------------------------


def _tool_id(message: ChatMessage) -> str:
    """The tool call a question or answer belongs to: their keys both end in
    it (``<record uuid>:<tool_use_id>``)."""
    return message.key.rsplit(":", 1)[-1] if ":" in message.key else ""


def _first_words(text: str, limit: int = 100) -> str:
    """A question's or an answer's first line in words, without its markdown
    marks, as a chat's messages read (#816); the line itself if that leaves
    nothing."""
    return first_spoken_line(text, limit) or _first_line(text, limit)


def decision_items(messages: Sequence[ChatMessage], turn: Optional[int]) -> List[ListItem]:
    answers = {_tool_id(m): m for m in messages if m.kind == ANSWER and _tool_id(m)}
    items: List[ListItem] = []
    for message in reversed(messages):  # newest first
        if message.kind != QUESTION or (turn is not None and message.turn != turn):
            continue
        answer = answers.get(_tool_id(message))
        question = _first_words(message.text)
        if answer is not None:
            said = _first_words(answer.text, 200)
            # An answer reads "Which colour? — Red"; the row has the question.
            if said.startswith(f"{question} — "):
                said = said[len(question) + 3:]
            said = said if len(said) <= 80 else said[:79] + "…"
            row = f"{question} You answered: {said}"
            detail = f"{message.text}\n\nYour answer:\n{answer.text}"
        else:
            row = f"{question} Not answered"
            detail = f"{message.text}\n\nNot answered."
        items.append(ListItem(row=row, detail=detail,
                              copy_text=answer.text if answer is not None else message.text,
                              copy_what="your answer" if answer is not None else "the question",
                              detail_name="Question and answer"))
    return items


# -- approvals (#564) ---------------------------------------------------------


def approval_items(approvals: Sequence[Sequence]) -> List[ListItem]:
    """Each approval decision, newest first: what was allowed or not, and who
    decided. Copy copies the command, to try or look up."""
    from .approvals import parse
    items: List[ListItem] = []
    for _turn, identity, text in reversed(list(approvals)):
        approval = parse(identity, text)
        items.append(ListItem(row=approval.row(), detail=approval.text,
                              copy_text=approval.command or approval.text,
                              copy_what="the command" if approval.command else "the decision",
                              detail_name="Approval"))
    return items


# -- tasks (#231) ---------------------------------------------------------------


def task_items(tasks: Sequence[TaskStep], turn: Optional[int]) -> List[ListItem]:
    """The task list in provider order, the order the provider works through
    it. For one turn, the tasks it added or changed."""
    total = len(tasks)
    items: List[ListItem] = []
    for position, task in enumerate(tasks, 1):
        if turn is not None and turn not in (task.turn, task.changed_turn):
            continue
        items.append(ListItem(row=tasklist.row(task), detail=tasklist.detail(task, position, total),
                              copy_text=task.subject, copy_what="the task",
                              detail_name=f"Task {position} of {total}"))
    return items


# -- subagents (#468) -------------------------------------------------------------


def subagent_items(subagents: Sequence[Subagent], turn: Optional[int],
                   now_ms: Optional[int] = None) -> List[ListItem]:
    """Newest first, as Commands are: the work going on now, or just done,
    is what's usually wanted, and a long chat can have dozens."""
    items: List[ListItem] = []
    for sub in reversed([s for s in subagents if turn is None or s.turn == turn]):
        copy_text = sub.report or sub.prompt
        items.append(ListItem(row=sub.row(now_ms), detail=sub.detail(now_ms),
                              copy_text=copy_text,
                              copy_what="the final report" if sub.report else "the prompt",
                              detail_name=f"Subagent {sub.name}", subagent=sub))
    return items


# -- all together --------------------------------------------------------------


def build(category: str, scope: str, messages: Sequence[ChatMessage],
          selected: Optional[ChatMessage], edits: Iterable[FileEdit],
          commands: Iterable[ToolCommand], describe_file: Callable,
          turn: Optional[int] = None,
          tasks: Sequence[TaskStep] = (),
          marks: str = DEFAULT_MARKS,
          subagents: Sequence[Subagent] = (),
          approvals: Sequence[Sequence] = (), cwd: str = "") -> List[ListItem]:
    """One kind's items. ``messages`` are the messages as the list shows them;
    ``selected`` is the message "This message" means (None: there's none),
    and ``turn`` its turn when that isn't its own (a queued message, not yet
    in a turn, means the latest). ``marks`` is how a changed file's lines
    are marked (Settings, #174)."""
    if category == APPROVALS:
        # The history has Codex's turn ids, not the list's turns, so this is
        # always the whole chat (#564).
        return approval_items(approvals)
    if scope == SCOPE_MESSAGE:
        if selected is None:
            return []
        turn = selected.turn if turn is None else turn
    else:
        turn = None
    if category == CODE:
        return code_items(messages, selected, scope, cwd)
    if category == LINKS:
        return link_items(messages, selected, scope, cwd)
    if category == FILES:
        return file_items(edits, turn, describe_file, marks)
    if category == COMMANDS:
        return command_items(commands, turn)
    if category == DECISIONS:
        return decision_items(messages, turn)
    if category == TASKS:
        return task_items(tasks, turn)
    if category == SUBAGENTS:
        return subagent_items(subagents, turn)
    return []


def empty_text(category: str, scope: str) -> str:
    """The list's one line when a kind has nothing."""
    where = "this message" if scope == SCOPE_MESSAGE else "this chat"
    if category == APPROVALS:
        where = "this chat"
    if scope == SCOPE_MESSAGE and category in TURN_KINDS:
        where = "this message's turn"
    return f"No {NOUNS.get(category, 'items')} in {where}."


def count_text(category: str, shown: int, total: int) -> str:
    """"Commands (12)" or "Commands (3 of 12)" for the list's label."""
    count = f"{total}" if shown == total else f"{shown} of {total}"
    return f"{TITLES.get(category, 'Items')} ({count})"
