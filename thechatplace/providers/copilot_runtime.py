"""Running GitHub Copilot CLI chats over ACP, without wx (#352).

The window will drive this the way it drives Codex's CodexChatRuntime: send,
queue, stop, answer a permission request, and get a state snapshot back
through ``on_update`` (from a worker thread; the window must hop to the UI
thread). CopilotChatState and CopilotRequest have the fields and methods the
window reads from their Codex equivalents, so the window can show either.

Safety rules, each with a test:

* **Copilot asks before it acts.** Every chat must be in agent or plan mode
  with allow_all off (plan mode writes only its own plan file, in Copilot's
  session folder, without asking), checked when the chat is opened and whenever Copilot reports
  a settings change; otherwise nothing is sent. A message starting with "/"
  is refused, because Copilot's slash commands include /allow-all.
* **Only one-time answers.** A permission request offers Allow Once and
  Deny, never Copilot's "always allow": a lasting grant would outlive what
  the person saw (the rule Codex follows, #284).
* **Billing.** The environment that could move billing or the account is
  stripped (platform_paths.copilot_child_environment), and after each turn
  the session's own log must say GitHub Copilot answered. Anything else stops
  every chat until The Chat Place restarts.
* **A prompt is never sent twice.** Stop cancels; it never resends.
* **No hook acts for the person.** A Copilot hook can approve a tool
  without a permission request, ACP ignores ``disableAllHooks``, and a
  project's hooks run without the folder being trusted, so nothing is opened
  or sent while copilot_hooks finds one; a turn whose log shows an approving
  hook ran stops the chat until the app restarts.
* **Not sent to while another Copilot has it open.** Copilot still records
  this app as the client when a terminal resumes one of its chats, so two
  other signs are checked. Before opening or sending: the session folder's
  ``inuse.<pid>.lock``, which a running Copilot with the chat open holds (a
  live process other than this app's Copilot means it's open elsewhere now).
  After the fact: the session's log, where another Copilot's
  ``session.resume`` or message shows the chat was used meanwhile; it must
  then be opened again (closed in this app's Copilot, then loaded) before
  anything more is sent. A terminal that opens the chat between the lock
  check and the prompt is caught only by the log, after that turn; every
  turn still asks before acting over ACP, so it's never a permission gap.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import difflib
import json
import os
from pathlib import Path
import re
import threading
import time
import unicodedata
from typing import Callable, Dict, List, NamedTuple, Optional

from .. import platform_paths
from ..sessions import IDLE, NEEDS_YOU, STATUS_UNAVAILABLE, WORKING
from ..usage import CONTEXT_WARNING
from . import copilot_acp, copilot_folder, copilot_hooks
from .copilot import EVENTS_FILE, client_of

AGENT_MODE = "https://agentclientprotocol.com/protocol/session-modes#agent"
#: Copilot's Plan mode: it plans and blocks its own edits outside its
#: session folder, and with allow-all off still asks before anything that
#: needs permission (probed on 1.0.105). Safe to send to, like agent mode.
PLAN_MODE = "https://agentclientprotocol.com/protocol/session-modes#plan"
#: The modes a chat may be in to be sent to. Autopilot, which turns
#: allow-all on, never is.
SAFE_MODES = (AGENT_MODE, PLAN_MODE)
#: What Copilot records as the client of the sessions this app starts: the
#: name it gives in initialize's clientInfo (another ACP client's chats say
#: "github/acp" or their own name, and a terminal chat says "github/cli").
OWN_CLIENT = copilot_acp.CLIENT_NAME
ALLOW_ONCE, REJECT = "allow_once", "reject_once"
COMMAND, FILES, OTHER = "command", "files", "other"
#: ACP tool kinds, as Copilot labels a permission request's tool call.
_FILE_KINDS = frozenset({"edit", "delete", "move"})
#: As Codex's queue (codex_runtime): enough to keep working, never unbounded.
MAX_QUEUED = 20
MAX_QUEUED_CHARS = 128_000
#: One message, at most (it reaches Copilot as one JSON line under
#: copilot_acp.MAX_MESSAGE_BYTES). Longer is refused before anything is sent.
MAX_MESSAGE_CHARS = 128_000
#: A diff longer than this can't be shown in full, so it can't be allowed.
MAX_DIFF_CHARS = 1_000_000
#: The most kept of any one text from Copilot. A command longer than this
#: can't be shown in full, so it can't be allowed either.
MAX_TEXT_CHARS = 65_536
#: Permission requests waiting in one chat, at most; more are cancelled.
MAX_REQUESTS = 8
#: How long Copilot gets to honour Stop before its process is closed.
CANCEL_GRACE_SECONDS = 15.0
#: Makes the clock a cancel starts; a test can swap it without touching
#: threading.Timer for the whole process.
_Timer = threading.Timer
#: Streamed text is shown at most this often, so a long answer in many tiny
#: chunks can't flood the window or hold up the reader thread.
CHUNK_NOTIFY_SECONDS = 0.05
#: The session log is written a moment after the turn's answer arrives.
BILLING_WAIT_SECONDS = 15.0
#: How long Restart Copilot lets turns on the Copilot it closed finish ending,
#: so the chat can be opened again straight away.
RESTART_WAIT_SECONDS = 5.0


def _content_diff(call: dict) -> tuple:
    """(diff, too long) from ACP's standard place, ``toolCall.content`` items
    of type "diff" (path, oldText, newText), as only the changed lines with
    one line around each. Copilot 1.0.103 sends ``rawInput.diff`` instead;
    this keeps edits reviewable if it moves. Never cut short: texts too long
    together aren't diffed at all (this runs on the reader thread), and the
    caller checks the diff's own length too."""
    content = call.get("content")
    if content is None:
        return "", False
    if not isinstance(content, list):
        raise CopilotChatError(UNANSWERABLE)
    items = []
    for item in content:
        if isinstance(item, dict) and item.get("type") == "diff":
            old = item.get("oldText") if isinstance(item.get("oldText"), str) else ""
            new = item.get("newText") if isinstance(item.get("newText"), str) else ""
            items.append((_text(item.get("path"), 4096), old, new))
    if sum(len(old) + len(new) for _path, old, new in items) > MAX_DIFF_CHARS:
        return "", True
    return "".join("".join(difflib.unified_diff(
        old.splitlines(keepends=True), new.splitlines(keepends=True),
        fromfile=path or "before", tofile=path or "after", n=1))
        for path, old, new in items), False


def _listed_command(entry):
    """One ``rawInput.commands`` entry's text: Copilot 1.0.103 sends objects
    such as {"identifier": "echo hi", "readOnly": false}; plain text is
    accepted too. None if it has no text."""
    if isinstance(entry, dict):
        entry = entry.get("identifier")
    return entry if isinstance(entry, str) else None


#: How Copilot says a sync command outlived its wait and runs on in the
#: background: the call is reported "completed" all the same (probed against
#: 1.0.105 for Kelly's review of 8345ddd).
_STILL_RUNNING = re.compile(r"<command (?:with shellId: (\S+) is still running|started in "
                            r"background with shellId: (\S+?)>)")


def _update_text(update: dict) -> str:
    """The text of a tool_call_update's output (rawOutput's and content's)."""
    pieces = []
    out = update.get("rawOutput")
    if isinstance(out, dict) and isinstance(out.get("content"), str):
        pieces.append(out["content"])
    for item in update.get("content") if isinstance(update.get("content"), list) else ():
        inner = item.get("content") if isinstance(item, dict) else None
        if isinstance(inner, dict) and isinstance(inner.get("text"), str):
            pieces.append(inner["text"])
    return "\n".join(pieces)[-20000:]


def _note_exits(chat, call_id: str, update: dict) -> None:
    """Follow the programs allowed here until they really end. "completed"
    alone doesn't mean that: a sync command still running when its wait runs
    out is reported completed too, and its real end comes later in another
    tool call that names its shell (read_powershell). A real end carries a
    shell_exit with its exit code, in Copilot's own structured output: never
    text in a command's output, which a program can print (Copilot's and
    Claude's reviews of the round answering Kelly's review of 8345ddd).
    Another shell's end counts only from the call that reads that shell."""
    raw = update.get("rawInput")
    if isinstance(raw, dict) and raw.get("shellId") is not None:
        chat.reads[call_id] = str(raw.get("shellId"))  # read_powershell and the like
    out = update.get("rawOutput") if isinstance(update.get("rawOutput"), dict) else {}
    contents = out.get("contents") if isinstance(out.get("contents"), list) else []
    exits = {str(item.get("shellId")) for item in contents
             if isinstance(item, dict) and item.get("type") == "shell_exit"}
    reading = chat.reads.get(call_id)
    if reading is not None and reading in exits:
        chat.shell_ended(reading)
    status = update.get("status")
    # A call's own structured exit ends it, even one that named its shell
    # (Claude's verification pass); another shell's, only as above.
    found = _STILL_RUNNING.findall(_update_text(update)) if status == "completed" else []
    still = (found[-1][0] or found[-1][1]) if found else None
    if status == "failed" or (status == "completed" and exits
                              and (still is None or still in exits)):
        chat.finished(call_id)
    elif status == "completed":
        if found:
            # Copilot's own marker comes last; any earlier one is output.
            shell = found[-1][0] or found[-1][1]
            # It runs on while later requests are checked: commands ask
            # until its end is seen (_Folder.background).
            chat.backgrounded(call_id, shell)
        # Otherwise how it ended isn't known: still counted as running, so
        # Auto's file changes ask, until Copilot is next started.


def asks_now(state, detail: bool = False) -> str:
    """What asks for now in a chat where something is answered for you, and
    why, in one place, so the status line, what's said and Chat Permissions
    agree (Kelly's review of 9064712: they said file changes were still
    allowed while a running program made them ask). "" when nothing does.
    Kept short: any command over 30 seconds says it (Kelly's review of
    5d378b4). ``detail`` adds what Stop does and doesn't do, for Chat
    Permissions, which has room for it and the button that helps."""
    moved = getattr(state, "location_changed", False)
    background = getattr(state, "background", False)
    running = getattr(state, "running", False)
    auto = getattr(state, "auto", False)
    parts = []
    if getattr(state, "rules_broken", False):
        parts.append("Commands ask until your copilot-rules.json is fixed.")
    if moved:
        parts.append("Commands in this chat ask until you use Restart Copilot, in Chat, Chat Settings, Chat Permissions, "
                     "since a command you allowed may have moved Copilot's shell.")
    program = True
    if background and not moved:
        parts.append("Commands and file changes ask while a program allowed here runs." if auto
                     else "Commands ask while a program allowed here runs.")
    elif running and auto:
        parts.append("File changes ask while a program allowed here runs.")
    else:
        program = False  # so "it", below, would have nothing to mean
        if moved and auto:
            parts.append("Auto's file changes are still answered for you.")
    if detail and program:
        parts.append(_STOP_DOESNT_END)
    return " ".join(parts)


def _without_asks(notice: str) -> str:
    """A chat's notice without the sentences saying why a request asks."""
    for text in _ASK_SENTENCES:
        notice = notice.replace(text, "")
    notice = _PATH_SENTENCE.sub("", _GIT_SENTENCE.sub("", notice))
    return " ".join(notice.split())


def notice_to_say(before: str, now: str) -> str:
    """What's new to say when a chat's notice goes from ``before`` to ``now``:
    nothing when only a reason for asking went (Kelly's review of 5d378b4: "Other.
    This asks..." becoming "Other." said "Other." again), and only what was
    added when something was."""
    if not now or now == before or now == _without_asks(before):
        return ""
    return now[len(before):].strip() if before and now.startswith(before) else now


def _folder_key(cwd: str) -> str:
    """A folder's key for _Folder: its real path, normalised. Reads the disk."""
    try:
        return os.path.normcase(os.path.realpath(cwd))
    except (OSError, ValueError, TypeError):
        return str(cwd)


def _answered(chat, call_id: str) -> None:
    """Note a command answered, by toolCallId (_remember_preview)."""
    chat.answered_calls[call_id] = True
    while len(chat.answered_calls) > MAX_PREVIEWS:
        chat.answered_calls.pop(next(iter(chat.answered_calls)))


#: The most tool calls whose preview is kept for one chat.
MAX_PREVIEWS = 64


def _count_for_sounds(chat, kind: str, update: dict) -> None:
    """Counts a tool as it starts, and an edit once it has worked, as Claude and Codex report
    theirs: one you decline, or that fails, changed nothing (#250). Only the first report of a
    call says its kind, so an edit's id is kept for the update that says it's done."""
    call_id = update.get("toolCallId")
    if kind == "tool_call":
        if update.get("kind") not in ("edit", "delete", "move"):
            chat.tools_started += 1
        elif isinstance(call_id, str) and len(chat.edit_calls) < 500:
            chat.edit_calls.add(call_id)
    if update.get("status") == "completed" and isinstance(call_id, str) and call_id in chat.edit_calls:
        chat.edit_calls.discard(call_id)
        chat.edits_made += 1


def _remember_preview(chat, update: dict) -> None:
    """Keep what a tool_call update says a command is, by its toolCallId.
    Once anything says it runs in the background, it stays so. A finished or
    failed one is no longer running."""
    raw = update.get("rawInput")
    call_id = update.get("toolCallId")
    if isinstance(call_id, str):
        _note_exits(chat, call_id, update)
    if not isinstance(raw, dict) or not isinstance(call_id, str):
        return
    background = (raw.get("mode") not in (None, "sync") or "detach" in raw
                  or "shellId" in raw)
    # Not one that's finished, even if its last update repeats how it ran
    # ("mode": "async"): that would start it again (Kelly's review of 5d378b4).
    if (background and call_id in chat.answered_calls
            and update.get("status") not in ("completed", "failed")):
        # Answered as a foreground command, it now runs in the background:
        # commands ask until its end is seen.
        chat.mark_background(call_id)
    before = chat.previews.pop(call_id, None)
    if "command" not in raw:
        if before is None and not background:
            return
        command = before[0] if before is not None else None
    else:
        command = raw.get("command") if isinstance(raw.get("command"), str) else None
        if before is not None and before[0] != command:
            command = None  # changed: not the command it first said
    if before is not None:
        background = background or before[1]
    chat.previews[call_id] = (command, background)
    while len(chat.previews) > MAX_PREVIEWS:
        chat.previews.pop(next(iter(chat.previews)))


def _preview(chat, request) -> tuple:
    """(the previewed command, whether it runs in the background), where
    whether is None when there was no preview of this very command: then it
    isn't answered for you either."""
    seen = chat.previews.get(request.item_id)
    if seen is None or seen[0] is None or seen[0] != request.command:
        return None, None
    return seen


def _command(raw: dict) -> tuple:
    """(command, too long) from ``rawInput``: ``command``, which is what
    runs, then any ``commands`` entry it doesn't already contain (Copilot
    lists each command it found in it). All of it must be shown in full to
    be allowed, so text longer than is kept makes a request that can only be
    denied, as does a command with no readable text at all."""
    command = raw.get("command")
    listed = raw.get("commands")
    listed = listed if isinstance(listed, list) else [] if listed is None else [listed]
    texts = [_listed_command(entry) for entry in listed]
    if command is not None and not isinstance(command, str):
        too_long = True
    elif not command:
        # Nothing to show of what runs but the list: every entry must be readable.
        too_long = any(text is None for text in texts)
    else:
        too_long = False
    parts = [command] if isinstance(command, str) and command else []
    parts += [text for text in texts if text and not (parts and text in parts[0])]
    too_long = too_long or any(len(part) > MAX_TEXT_CHARS for part in parts)
    shown = "\n".join(parts)
    return shown[:MAX_TEXT_CHARS], too_long or len(shown) > MAX_TEXT_CHARS


@dataclass(frozen=True)
class ContextReport:
    """How full the context is, as the window reads a Codex token report:
    ``share`` (0 to 1) of ``context_window`` tokens, from usage_update."""
    share: float
    context_window: int


# -- A turn, and Stop (#758) ---------------------------------------------------
#
# Each turn has one record, _Turn, and Stop's report comes only from it.
# Four local fixes (#386, #395, #414, #758) had each patched a gap between
# flags read at one moment and acted on at another; now every change to a
# turn's record is made under the runtime's lock, in the same locked step as
# whatever it records (the prompt queued, the cancel queued), so a Stop sees
# a turn either before or after each step, never in the middle of one.
#
# Where the prompt is (_Turn.prompt). The turn's thread moves it, except
# PENDING to HELD_BACK, which Stop does:
#: Begun; the turn hasn't yet decided to send its prompt.
PENDING = "pending"
#: Stop came first: the prompt is never sent and comes back unsent.
HELD_BACK = "held back"
#: Queued to Copilot, in the locked step that decided to send it. Only now
#: can a cancel follow it (one sent before would be ignored, #372).
QUEUED = "queued"
#: The prompt couldn't be queued (Copilot closing, or too much waiting).
NOT_QUEUED = "not queued"
#: Copilot's prompt has returned (or never went): only this app's checks
#: are left, so there's nothing for Stop to cancel. Not necessarily an
#: answer: a cancel, a refusal or Copilot's process ending return it too.
RETURNED = "returned"
#: Over: the chat isn't busy, and the next turn has a record of its own.
FINISHED = "finished"
#
# What Stop has done in a turn (_Turn.stop). Only stop() moves it:
#: No Stop yet.
NOT_STOPPED = "not stopped"
#: Stopped, with nothing to send: the prompt was held back, never went, or
#: had already returned.
ASKED = "asked"
#: A cancel is queued to Copilot, and _Turn.timer closes Copilot if it
#: doesn't stop in time.
CANCEL_SENT = "cancel sent"
#: The cancel couldn't go out: Copilot is closing, and the turn ends with it.
CANCEL_NOT_SENT = "cancel not sent"
#: Sending the cancel failed for another reason (_cancel raised): nothing
#: will close Copilot, and another Stop tries again.
CANCEL_FAILED = "cancel failed"

# What Stop tells the window (Stopped.report), worked out from the turn's
# record by _stop_report:
#: No turn was running.
NOTHING_RUNNING = "nothing running"
#: Stopped before the message went: it comes back unsent (#405).
BEFORE_SENDING = "before sending"
#: Copilot's prompt had returned; the turn was only being checked (#386).
CHECKING = "checking"
#: Nothing could be cancelled: Copilot is closing, or the message never
#: went to it (#405, #758).
NOT_ANSWERING = "not answering"
#: A cancel went, with the clock that closes Copilot if it doesn't stop.
CANCELLED = "cancelled"
#: A cancel had already gone in this turn, with its clock running: this
#: Stop sent nothing and left the clock alone, so the forced close comes
#: when the first Stop said it would, not a full grace from now (#405).
ALREADY_ASKED = "already asked"
#: The cancel couldn't be sent for a reason of this app's own.
COULDNT_ASK = "couldn't ask"
#: Reports where Stop reached a running turn, which then ends as
#: interrupted (or is closed): the window ties the Stop to it (#915).
STOPPED_A_TURN = (BEFORE_SENDING, CANCELLED, ALREADY_ASKED)


def _stop_report(prompt: str, before: str, after: str) -> str:
    """What a Stop says, from where the turn's prompt was and what Stop had
    done in the turn before and after this Stop, all read in one locked
    step."""
    if prompt == HELD_BACK:
        return BEFORE_SENDING
    if prompt == RETURNED:
        return CHECKING
    if prompt != QUEUED:
        return NOT_ANSWERING  # NOT_QUEUED: the message never went
    if before == CANCEL_SENT:
        return ALREADY_ASKED
    return {CANCEL_SENT: CANCELLED, CANCEL_FAILED: COULDNT_ASK}.get(after, NOT_ANSWERING)


class Stopped(NamedTuple):
    """What a Stop found, read under the runtime's lock: the window's own
    copy of the chat's state can lag behind it (Kelly, #372)."""
    #: The messages that were still waiting, given back unsent.
    waiting: tuple = ()
    #: What happened (NOTHING_RUNNING, BEFORE_SENDING, CHECKING,
    #: NOT_ANSWERING, CANCELLED, ALREADY_ASKED or COULDNT_ASK): the window
    #: says only this, through said().
    report: str = NOTHING_RUNNING
    #: The turn it was for, as the chat's state names turns
    #: (CopilotChatState.turn_id); "" when no turn was running. The window
    #: ties the Stop to it, so only that turn's ending is "stopped" (#915).
    turn_id: str = ""

    def said(self, title: str, name: str, waiting: tuple = ()) -> str:
        """The window's words for this Stop, for chat ``title`` on provider
        ``name``, before any messages given back are mentioned. ``waiting``:
        the messages coming back to the message box, which mean something
        did happen, so it isn't "nothing to stop" (#386)."""
        end = "." if waiting else ", so there's nothing to stop."
        if self.report == CHECKING:
            # Neutral: the prompt also returns for a cancel, a refusal or
            # Copilot ending, and only the checks after it say which (#386).
            return f"{title}: The Chat Place is checking how {name}'s turn ended{end}"
        if self.report == BEFORE_SENDING:
            return f"{title}: Stopped before your message went to {name}."
        if self.report == ALREADY_ASKED:
            return f"{title}: Already asked {name} to stop; The Chat Place closes it if it doesn't."
        if self.report == CANCELLED:
            # As every chat's Stop says (#915): "<chat>: stopped." follows
            # when the turn ends. If Copilot doesn't stop within
            # CANCEL_GRACE_SECONDS, The Chat Place closes it, and says so then.
            return "Stopping."
        if self.report == COULDNT_ASK:
            return f"{title}: The Chat Place couldn't ask {name} to stop. Press Stop to try again."
        # NOTHING_RUNNING or NOT_ANSWERING: the turn ended meanwhile, Copilot
        # is closing and the turn ends with it, or the message never went.
        return f"{title}: {name} isn't answering{end}"


#: Said, and nothing sent, when a chat meant to start in plan mode couldn't.
PLAN_NOT_SET = ("Copilot couldn't start this chat in plan mode, so nothing was sent. Use "
                "Change Permission Mode to choose plan or agent mode, then send again.")
#: Said, and nothing sent, when a chat opened again isn't in the mode last
#: chosen for it and Copilot wouldn't switch it back (#424).
MODE_NOT_KEPT = ("Copilot opened this chat in another mode than the one chosen for it and "
                 "couldn't switch it back, so nothing was sent. Use Change Permission Mode "
                 "to choose plan or agent mode, then send again.")
#: The same for agent mode, asked for when Copilot starts a chat in another
#: (New Session's Agent, or a chat for an agent conversation).
AGENT_NOT_SET = ("Copilot couldn't start this chat in agent mode, so nothing was sent. Use "
                 "Change Permission Mode to choose plan or agent mode, then send again.")
#: Problems that only a switch of mode clears.
MODE_PROBLEMS = (PLAN_NOT_SET, AGENT_NOT_SET, MODE_NOT_KEPT)
#: Said when Continue Here's history is still waiting for a message to go.
PREAMBLE_WAITING = ("The conversation so far goes with your next message. If you close The Chat "
                    "Place first, the copy carries on without it.")


def _too_long_with(preamble: str) -> str:
    """Continue Here's history goes in the same prompt as the first message
    (#423), so the limit is on the two together: how long yours can be."""
    return ("That message is too long to send to Copilot with the conversation so far "
            f"({len(preamble):,} characters) ahead of it; shorten it to "
            f"{max(0, MAX_MESSAGE_CHARS - len(preamble)):,} characters or put the long "
            "part in a file.")


#: What allowed a request answered for you, said before it (copilot_folder).
_BY = {copilot_folder.AUTO: "", copilot_folder.RULE: " (your rule)",
       copilot_folder.CHAT: " (allowed for this chat)"}

#: Said when Copilot leaves agent mode while a chat is in Auto.
AUTO_ENDED = ("This chat is no longer in Auto, since Copilot isn't in agent mode: it asks "
              "before it acts again.")


#: Said when your rule or a kept command asks only because Auto changed a file.
ASKS_ONCE = ("This asks although your rules or the chat's kept commands allow it, since Auto "
             "changed a file in this folder that it may run. Once you allow it yourself, they "
             "can be answered for you again.")
#: Said when your rule or a kept command asks once in a chat opened again.
REOPENED_ASKS = ("This asks although your rules or the chat's kept commands allow it, since this "
                 "chat was opened again and what Auto may have changed here before isn't known. "
                 "Once you allow it yourself, they can be answered for you again.")
_STOP_DOESNT_END = ("Stopping it in Copilot doesn't end it; Restart Copilot, in Chat, "
                    "Chat Settings, Chat Permissions, does.")
#: Said when Auto's file change asks because an allowed program may be running.
STILL_RUNNING_ASKS = ("This file change asks, since a program allowed in this folder may still "
                      "be running and could use it. It's answered for you again once Copilot "
                      f"says the program ended. {_STOP_DOESNT_END}")
#: Said when something would answer a command, but these make it ask.
MOVED_ASKS = ("This asks since a command you allowed may have moved Copilot's shell. Restart "
              "Copilot, in Chat, Chat Settings, Chat Permissions, clears that.")
BACKGROUND_ASKS = ("This asks while a program allowed here runs in the background. It's answered "
                   "for you again once it ends.")
RUNS_IN_BACKGROUND_ASKS = "This asks since Copilot will run it in the background."
NOT_DESCRIBED_ASKS = "This asks since Copilot didn't describe it before asking."
ANOTHER_WAITING_ASKS = "This asks since another command is waiting for your answer."
PLAN_MODE_ASKS = "This asks since this chat is in plan mode."
_ASK_SENTENCES = (ASKS_ONCE, REOPENED_ASKS, STILL_RUNNING_ASKS, MOVED_ASKS, BACKGROUND_ASKS,
                  RUNS_IN_BACKGROUND_ASKS, NOT_DESCRIBED_ASKS, ANOTHER_WAITING_ASKS,
                  PLAN_MODE_ASKS, copilot_folder.CANT_FOLLOW_ASKS,
                  copilot_folder.MORE_AFTER_ASKS, copilot_folder.EXACT_RULE_ASKS,
                  copilot_folder.UNUSABLE_RULE_ASKS, copilot_folder.TOO_BROAD_ASKS,
                  copilot_folder.RULES_BROKEN_ASKS)
#: copilot_folder's reasons for git, one sentence each, a setting's name
#: within one having no space after its dot.
_GIT_SENTENCE = re.compile(r"git asks here .+?\.(?= |$)")
#: copilot_folder._PATH_INSIDE_ASKS, whose folder can't be known here.
_PATH_SENTENCE = re.compile(r"This asks since .+?, on your PATH, is inside this chat's folder or "
                            r"is a relative path, so a program there could stand in for the one "
                            r"named\.")


def _ask_reason(chat, request, covered, why: str, *, running: bool, background: bool,
                another_waiting: bool, ask_once: bool) -> str:
    """Why a request that Auto, a rule or a kept command would answer asks
    instead, as one short sentence (call with the lock held). "" if nothing
    would have answered it, which needs no saying. Every prompt of that kind
    says why, or it sounds like the rule stopped working (Kelly's reviews of
    8345ddd and 5d378b4)."""
    if request.method == FILES:
        return STILL_RUNNING_ASKS if covered is not None and running else ""
    if request.method != COMMAND or (covered is None and not why):
        return ""
    if chat.location_changed:
        return MOVED_ASKS
    if background:
        return BACKGROUND_ASKS
    if covered is None:
        return why
    if chat.mode != AGENT_MODE:
        return PLAN_MODE_ASKS
    seen = _preview(chat, request)[1]
    if seen is not False:
        return RUNS_IN_BACKGROUND_ASKS if seen else NOT_DESCRIBED_ASKS
    if another_waiting:
        return ANOTHER_WAITING_ASKS
    if ask_once and covered.by in (copilot_folder.RULE, copilot_folder.CHAT):
        # Said truly: an edit Auto made, or a chat opened again where earlier
        # edits aren't known (Kelly's review of 9064712).
        return ASKS_ONCE if chat.edited else REOPENED_ASKS
    return ""


#: Said once a run when your rules file for Copilot can't be used.
RULES_PROBLEM = ("Your rules file for Copilot, copilot-rules.json, {problem}, so every command "
                 "asks until it's fixed. Chat, Chat Settings, Chat Permissions says where it is.")


#: Said when a chat's folder is a whole drive or the home folder.
TOO_BROAD = ("Auto isn't offered for this chat's folder: it's a whole drive, your home folder or "
             "a folder holding it, the temp folder, a network path, or it's inside a folder "
             "whose files can make a program run, such as .git, .vscode or your home folder's "
             "settings. Start a Copilot chat in a project's own folder to use it.")


#: Said when an organisation's Copilot policy is on this computer.
MANAGED = ("Your organisation manages GitHub Copilot on this computer, so The Chat Place doesn't "
           "answer Copilot's requests for you here: each one asks.")


def copilot_managed() -> bool:
    """Whether an organisation has put Copilot CLI policy on this computer
    (copilot_hooks reads the same places). GitHub documents no policy that
    says whether automatic approval is allowed, so any policy at all is
    taken as "a person approves each request" (#426, Tim's question)."""
    try:
        return bool(platform_paths.copilot_policy_texts())
    except Exception:  # noqa: BLE001 - can't tell: taken as managed
        return True


class CopilotChatError(Exception):
    """A reason a chat can't do something now, in words to show."""


UNANSWERABLE = "Copilot asked in a way The Chat Place can't answer safely."


@dataclass(frozen=True)
class CopilotChatState:
    """The fields of codex_runtime.CodexChatState the window reads."""
    native_id: str
    state: str
    turn_id: str = ""
    outcome: str = ""
    replies: tuple = field(default=(), repr=False)
    requests: tuple = field(default=(), repr=False)
    queued: tuple = field(default=(), repr=False)
    unsent: tuple = field(default=(), repr=False)
    problem: str = ""
    file_changes: tuple = field(default=(), repr=False)
    started_at: float = 0
    activity: str = field(default="", repr=False)
    notice: str = ""
    token_usage: object = None
    context_epoch: int = 0
    tasks: tuple = field(default=(), repr=False)
    plan_received: bool = False
    permission_notices: tuple = field(default=(), repr=False)
    changed_paths: tuple = field(default=(), repr=False)
    #: This turn's tool calls started, for sounds (#250), and its edits, ACP's
    #: edit, delete and move kinds, counted once they've worked.
    tools_started: int = 0
    edits_made: int = 0
    #: Context used and its size, from Copilot's usage_update (0 if unknown).
    context_used: int = 0
    context_size: int = 0
    #: Copilot has answered; only this app's checks (billing, the log) are
    #: left, so Stop has nothing to cancel.
    checking: bool = False
    #: Copilot's mode for this chat (AGENT_MODE, PLAN_MODE, …).
    mode: str = ""
    #: The model this chat uses, and the ones Copilot offers it.
    model: str = ""
    models: tuple = field(default=(), repr=False)
    #: Auto is on (copilot_folder), and the requests answered for you, by
    #: Auto, a rule or Allow for This Chat, the last ones said
    #: ((count, summary)).
    auto: bool = False
    auto_allowed: tuple = field(default=(), repr=False)
    #: A command you allowed may have moved Copilot's shell: commands ask.
    location_changed: bool = False
    #: Auto, a rule or a kept command may answer requests in this chat.
    answering: bool = False
    rules_broken: bool = False
    #: A program allowed in this folder may still be running: Auto's file
    #: changes ask (Kelly's review of 9064712: the window said they were
    #: still allowed).
    running: bool = False
    #: One runs in the background: commands ask too, until it ends.
    background: bool = False
    #: The turn a Stop you pressed ended (#915), as turn_id names it; "" if
    #: none. Set by the runtime under its lock, so the window needn't guess
    #: from its own copy of the state, which can lag. An automatic stop
    #: (hold) isn't yours, and doesn't set it.
    stopped_turn: str = ""


def _text(value, limit: int = MAX_TEXT_CHARS) -> str:
    return value[:limit] if isinstance(value, str) else ""


@dataclass(frozen=True)
class CopilotRequest:
    """A permission request, with the methods the window's approval dialog
    calls on a codex_requests.CodexRequest."""
    request_id: object
    method: str
    item_id: str
    title: str = ""
    command: str = field(default="", repr=False)
    file_name: str = field(default="", repr=False)
    diff: str = field(default="", repr=False)
    #: The command or change was too long to show in full: it can only be
    #: denied.
    too_long: bool = False
    #: ACP kind -> Copilot's optionId, for the one-time choices it offered.
    choices: tuple = ()
    #: Every file the request names (its locations, and each file in its
    #: diff), for Auto (copilot_folder).
    paths: tuple = ()
    #: ACP's kind for the tool call ("execute", "edit", "move", …).
    tool_kind: str = ""
    #: A path was cut short to keep: what's kept can't be checked, so
    #: nothing answers it for you (Copilot's review of the fixes).
    paths_too_long: bool = False
    turn_id: str = ""
    questions: tuple = ()

    @classmethod
    def decode(cls, request_id, params: dict, turn_id: str = "") -> "CopilotRequest":
        call = params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {}
        raw = call.get("rawInput") if isinstance(call.get("rawInput"), dict) else {}
        kind = _text(call.get("kind"))
        options = params.get("options")
        if not isinstance(options, list):
            raise CopilotChatError(UNANSWERABLE)
        choices = []
        for option in options:
            if isinstance(option, dict) and option.get("kind") in (ALLOW_ONCE, REJECT):
                if isinstance(option.get("optionId"), str) and option["optionId"]:
                    choices.append((option["kind"], option["optionId"]))
        if not any(k == REJECT for k, _ in choices):
            raise CopilotChatError(UNANSWERABLE)
        raw_diff = raw.get("diff") if isinstance(raw.get("diff"), str) else ""
        diff, diff_too_long = (raw_diff, False) if raw_diff else _content_diff(call)
        command, command_too_long = _command(raw)
        named = [raw.get("fileName")]
        for location in call.get("locations") if isinstance(call.get("locations"), list) else ():
            if isinstance(location, dict):
                named.append(location.get("path"))
        for item in call.get("content") if isinstance(call.get("content"), list) else ():
            if isinstance(item, dict) and item.get("type") == "diff":
                named.append(item.get("path"))
        paths_too_long = any(isinstance(p, str) and len(p) > 4096 for p in named)
        paths = [_text(p, 4096) for p in named]
        from ..changes import parse_git_diff
        paths += [path for path, _hunks in parse_git_diff(raw_diff)]
        return cls(request_id=request_id,
                   method=COMMAND if kind == "execute" else FILES if kind in _FILE_KINDS else OTHER,
                   item_id=_text(call.get("toolCallId"), 200), title=_text(call.get("title"), 500),
                   command=command, file_name=_text(raw.get("fileName"), 4096),
                   diff=diff[:MAX_DIFF_CHARS],
                   too_long=diff_too_long or command_too_long or len(diff) > MAX_DIFF_CHARS,
                   choices=tuple(choices), turn_id=turn_id,
                   paths=tuple(dict.fromkeys(p for p in paths if p)), tool_kind=kind,
                   paths_too_long=paths_too_long)

    def offered(self):
        """Allow Once (if Copilot offered it) then Deny; never "always"."""
        kinds = [k for k, _ in self.choices]
        if self.too_long:
            return (REJECT,) if REJECT in kinds else ()  # can't be seen, can't be allowed
        return tuple(k for k in (ALLOW_ONCE, REJECT) if k in kinds)

    def reviewable(self, file_detail: str = "") -> bool:
        """Whether there's enough to review for an allowing answer."""
        if self.too_long:
            return False
        if self.method == COMMAND:
            return bool(self.command.strip())
        if self.method == FILES:
            return bool(self.diff.strip() or file_detail)
        return bool(self.title.strip())

    def choice_text(self, decision: str) -> str:
        labels = {ALLOW_ONCE: "&Allow Once", REJECT: "&Deny"}
        if decision not in labels:
            raise ValueError("Unsupported Copilot approval choice")
        return labels[decision]

    def detail(self, file_detail: str = "") -> str:
        """The whole request in plain words, as an approval dialog shows it."""
        parts = [self.title] if self.title else []
        if self.method == COMMAND and (self.command or self.too_long):
            if self.command:
                parts.append("Command:\n" + self.command)
            if self.too_long:
                parts.append("This command is too long to show in full, or isn't plain text, "
                             "so it can only be denied. Ask Copilot to run it in smaller steps.")
        elif self.method == FILES:
            if self.file_name:
                parts.append("File:\n" + self.file_name)
            parts.append("Changes:\n" + (self.diff or file_detail
                                        or "The changes aren't available to review. Deny it."))
            if self.too_long:
                parts.append("This change, or something with it, is too long to show in full, "
                             "so it can only be denied. Ask Copilot to make it in smaller steps.")
        elif self.too_long:
            parts.append("Part of this request is too long to show in full, so it can only be "
                         "denied. Ask Copilot to do it in smaller steps.")
        return "\n\n".join(parts) or "Copilot wants to use a tool. Deny it if you're not sure."

    def summary(self) -> str:
        """A short spoken line about what's wanted."""
        if self.method == COMMAND:
            return "Command: " + (self.command.splitlines()[0] if self.command else self.title)
        if self.method == FILES:
            return "File change: " + (self.file_name or self.title)
        return self.title or "Copilot wants to use a tool."

    def approval_answer(self, decision: str) -> dict:
        option = dict(self.choices).get(decision)
        if decision not in self.offered() or option is None:
            raise ValueError("Unsupported Copilot approval choice")
        return {"outcome": {"outcome": "selected", "optionId": option}}


def _visible_start(text: str) -> str:
    """The text from its first visible character: spaces, byte-order marks,
    zero-width and other format characters dropped, as Copilot's own
    trimming may drop them, so none of them can hide a leading "/"."""
    index = 0
    while index < len(text) and (text[index].isspace() or text[index] in _BLANKS
                                 or unicodedata.category(text[index]) in _HIDDEN):
        index += 1
    return text[index:]


#: Character kinds with nothing to see: controls, format characters,
#: combining marks and separators.
_HIDDEN = frozenset({"Cc", "Cf", "Mn", "Me", "Zs", "Zl", "Zp"})
#: Letters that draw nothing (Hangul fillers, the blank Braille pattern).
_BLANKS = frozenset("\u115f\u1160\u3164\uffa0\u2800")


def _settings(options) -> dict:
    """{"mode": …, "allow_all": …} from ACP configOptions (missing: "")."""
    values = {"mode": "", "allow_all": ""}
    if isinstance(options, list):
        for option in options:
            if isinstance(option, dict) and option.get("id") in values:
                values[option["id"]] = _text(option.get("currentValue"), 500)
    return values


#: More models than any plan offers: a longer list is cut short.
MAX_MODELS = 100


def _shown(text: str) -> bool:
    """Text to show in a list: something visible, and nothing that moves
    or hides what's around it (control and format characters)."""
    return (any(not (c.isspace() or c in _BLANKS or unicodedata.category(c) in _HIDDEN)
                for c in text)
            and not any(unicodedata.category(c) in ("Cc", "Cf") for c in text))


def _flat_options(items):
    """A select's options, with one level of ACP's option groups
    (SessionConfigSelectGroup: a dict with its own "options" list) read in
    place, in order. Anything else odd is passed on for the caller to skip."""
    if not isinstance(items, list):
        return
    for item in items:
        if isinstance(item, dict) and "value" not in item and isinstance(item.get("options"), list):
            yield from item["options"]
        else:
            yield item


def _models(options):
    """(current model, ((value, label), …)) from ACP configOptions' "model"
    choice, or None when they don't have one. Copilot lists only what the
    account's plan allows, and each label says the premium requests a turn
    costs ("GPT-5 (1x)"); a model listed twice is listed once, with its
    cost if either says it. ACP lets a select's options come in groups
    ({"group", "name", "options": [...]}); one level of those is read as
    one list, in order."""
    if not isinstance(options, list):
        return None
    for option in options:
        if not isinstance(option, dict) or option.get("id") != "model":
            continue
        choices, costed = {}, set()
        for item in _flat_options(option.get("options")):
            value = _text(item.get("value"), 200) if isinstance(item, dict) else ""
            if not value or not _shown(value):
                continue
            name = " ".join(_text(item.get("name"), 200).split()) or value
            meta = item.get("_meta") if isinstance(item.get("_meta"), dict) else {}
            usage = " ".join(_text(meta.get("copilotUsage"), 20).split())
            label = f"{name} ({usage})" if usage else name
            if value not in choices or (usage and value not in costed):
                choices[value] = label if _shown(label) else value
                if usage:
                    costed.add(value)
            if len(choices) >= MAX_MODELS:
                break
        return _text(option.get("currentValue"), 200), tuple(choices.items())
    return None


def usage_kinds(events_path: Path, offset: int = 0) -> tuple:
    """The ``provider.kind`` of each session.usage_record written to the
    session's log after byte ``offset``, oldest first: who answered."""
    try:
        handle = open(events_path, "rb")
    except OSError:
        return ()
    with handle:
        # Everything this turn wrote, line by line: one turn can call the
        # model several times, and an early call's record counts too.
        try:
            handle.seek(offset)
            lines = [raw for raw in handle if b"session.usage_record" in raw]
        except OSError:
            return ()  # not readable this moment: no record yet, checked again
    kinds = []
    for raw in lines:
        try:
            event = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            continue
        if not isinstance(event, dict) or event.get("type") != "session.usage_record":
            continue
        data_ = event.get("data")
        usage = data_.get("usage") if isinstance(data_, dict) else None
        provider = usage.get("provider") if isinstance(usage, dict) else None
        if isinstance(provider, dict):
            kinds.append(_text(provider.get("kind"), 100))
    return tuple(kinds)


def log_events(events_path: Path, offset: int, types, end: Optional[int] = None) -> list:
    """(type, data) for each event of one of ``types`` written to the
    session's log after byte ``offset`` (and before byte ``end``, if given),
    oldest first."""
    try:
        handle = open(events_path, "rb")
    except OSError:
        return []
    marks = [f'"{name}"'.encode() for name in types]
    with handle:
        try:
            handle.seek(offset)
            data = handle.read() if end is None else handle.read(max(0, end - offset))
        except OSError:
            return []
    lines = [raw for raw in data.splitlines() if any(mark in raw for mark in marks)]
    found = []
    for raw in lines:
        try:
            event = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            continue
        if isinstance(event, dict) and event.get("type") in types:
            data_ = event.get("data")
            found.append((event["type"], data_ if isinstance(data_, dict) else {}))
    return found


#: What another Copilot leaves in a session's log when it uses the chat: it
#: reopens it (session.resume), and sends to it (user.message). Copilot
#: still records this app as the client afterwards, so the log is the sign.
_ELSEWHERE_EVENTS = ("session.resume", "user.message")


def _prompts(events) -> int:
    """The person's messages among ``events``: user.message events that
    aren't a sub-agent's (those name the task in parentAgentTaskId)."""
    return sum(kind == "user.message" and not data_.get("parentAgentTaskId")
               for kind, data_ in events)


def copilot_own_file(path: str, own_folder) -> bool:
    """A file in this chat's own session folder (``own_folder``, the one its
    events.jsonl is in), such as the plan.md plan mode keeps: Copilot's
    bookkeeping, not the work, so never a changed file. Only that chat's:
    a file in another chat's folder, or elsewhere under Copilot's own,
    is still listed if a tool changed it. In agent and plan mode alike: the
    folder is Copilot's whichever mode wrote to it, and the mode a file was
    written in isn't recorded with it."""
    if not own_folder:
        return False
    try:
        own = os.path.normcase(os.path.normpath(str(own_folder)))
        here = os.path.normcase(os.path.normpath(path))
    except (OSError, ValueError, TypeError):
        return False
    return here == own or here.startswith(own + os.sep)


def _edited_paths(events, own_folder=None) -> tuple:
    """The files ``events`` show a tool changing, in order, once each: a
    successful tool.execution_complete's ``fileEdits`` paths, as Changed
    Files reads them (copilot.CopilotParser). For an agent conversation's
    hand-off (#369). ``own_folder``: the chat's session folder, whose
    files are Copilot's own (copilot_own_file)."""
    paths = []
    for kind, data_ in events:
        entries = data_.get("fileEdits") if kind == "tool.execution_complete" else None
        if data_.get("success") is not True or not isinstance(entries, list):
            continue
        for entry in entries:
            path = _text(entry.get("path"), 1000) if isinstance(entry, dict) else ""
            if path and path not in paths and not copilot_own_file(path, own_folder):
                paths.append(path)
    return tuple(paths)


def _hook_ran(events) -> bool:
    """Whether an approving hook (copilot_hooks) ran, from hook.start events."""
    return any(kind == "hook.start" and isinstance(data_.get("hookType"), str)
               and data_["hookType"].lower() in copilot_hooks.APPROVING_EVENTS
               for kind, data_ in events)


#: A hook answered though none was found: wherever it is, it's still
#: there, so this stays until The Chat Place restarts.
IN_USE = ("This Copilot chat is open in another Copilot. Close it there, then open it here "
          "again.")
HOOK_ANSWERED = ("A Copilot hook answered a permission question for you in this turn, though "
                 "The Chat Place found no hook that could. It won't send to this chat again; "
                 "check Copilot's hooks and plugins.")


def hooks_refusal(places) -> str:
    """Why nothing is sent while a hook that counts exists, or ""."""
    if not places:
        return ""
    return ("Copilot is set up with a hook that could act without asking you "
            f"({places[0]}), so The Chat Place won't send to Copilot in this folder. "
            "Use Copilot CLI here instead, or remove the hook if you don't need it.")


def _follow(chat: "_Chat", locations) -> bool:
    """Add the folders a command may have left Copilot's shell in to the
    ones kept for the chat (call with the lock held). False if that's more
    than copilot_folder keeps track of, when commands should ask instead."""
    kept = tuple(dict.fromkeys([*(chat.locations or (chat.cwd,)), *locations]))
    if len(kept) > copilot_folder.MAX_LOCATIONS:
        return False
    chat.locations = kept
    return True


def _check_folder(cwd: str) -> None:
    """Copilot works in one project folder: never a whole drive, a share's
    root, / or a device path (platform_paths.is_specific_folder, as #334
    refuses them for Codex)."""
    if (not isinstance(cwd, str) or not platform_paths.is_specific_folder(cwd)
            or not os.path.isdir(cwd)):
        raise CopilotChatError("Choose a project folder for Copilot to work in, not a whole "
                               "drive or the top of the computer.")


def _size(path: Path) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _whole_lines_end(path: Path) -> int:
    """Where the log's last complete line ends: just past its last newline.
    A line another Copilot is still writing is after this, so the next check
    reads it whole rather than both checks seeing half of it (Kelly, #364)."""
    try:
        handle = open(path, "rb")
    except OSError:
        return 0
    with handle:
        try:
            end = handle.seek(0, os.SEEK_END)
            position = end
            while position > 0:
                start = max(0, position - 65536)
                handle.seek(start)
                chunk = handle.read(position - start)
                newline = chunk.rfind(b"\n")
                if newline >= 0:
                    return start + newline + 1
                position = start
        except OSError:
            return 0
    return 0


_LOCK = re.compile(r"inuse\.(\d{1,10})\.lock")


def locked_elsewhere(folder: Path, is_own=None) -> bool:
    """Whether a running Copilot other than this app's has the chat open.
    Copilot (1.0.103) holds ``inuse.<pid>.lock`` in the session folder while
    it has a chat open, named for the process, and leaves it behind when it
    exits. So a lock counts only if that
    process is running now and was already running when the lock was written:
    process ids are handed out again, and a later process with a stale lock's
    id has nothing to do with the chat."""
    try:
        names = [entry.name for entry in os.scandir(folder)]
    except FileNotFoundError:
        return False  # no session folder: nothing holds it
    except OSError:
        return True  # can't look: it can't be ruled out
    locks = {}
    for name in names:
        match = _LOCK.fullmatch(name)
        if not match or (is_own is not None and is_own(int(match.group(1)))):
            continue
        # Only lock files are looked at, each on its own: others come and go
        # (.hold, temporary files) and must not switch the check off (Kelly).
        try:
            locks[int(match.group(1))] = os.stat(folder / name).st_mtime
        except FileNotFoundError:
            continue  # released while looking
        except OSError:
            return True
    if not locks:
        return False
    started = platform_paths.processes_started_at(locks)
    return any(pid in started and started[pid] <= written + 2  # filesystem times are coarse
               for pid, written in locks.items())


class _Folder:
    """What every chat in one real folder shares (Kelly's review of 8345ddd:
    chat A's Auto edit of .npmrc didn't make chat B's npm test rule ask):
    whether Auto changed a file there since a command you allowed covered
    by a rule or kept command, how many changes Auto made, and the programs
    allowed there that may still be running, as (chat, toolCallId)."""

    def __init__(self, key: str = ""):
        self.key = key
        self.edited = False
        self.edit_seq = 0
        #: (chat, toolCallId) -> the Copilot connection it runs under: one
        #: from a Copilot that has since stopped no longer counts (Claude's
        #: review of the round answering Kelly's review of 8345ddd).
        self.running: dict = {}
        #: (chat, shellId) -> toolCallId of an allowed command Copilot moved
        #: to the background: its real end names the shell, not the call.
        self.shells: dict = {}
        #: (chat, toolCallId) of allowed commands running in the background:
        #: while one is live, commands ask too, since it may change the folder
        #: while they're checked. Not for ever: until it ends (Kelly's review
        #: of 9064712: one slow npm test made every command ask until restart).
        self.background: set = set()


    def live(self) -> set:
        """toolCallIds that may still be running, under a live Copilot."""
        return {call for (_chat, call), connection in self.running.items()
                if connection is None or not getattr(connection, "closed", False)}

    def live_background(self) -> bool:
        """Whether an allowed command may still be running in the background."""
        live = self.live()
        return any(call in live for _chat, call in self.background)


class _Turn:
    """One turn's record, the only place where it stands with Copilot and
    with Stop (#758). Read and changed only under the runtime's lock. A new
    turn gets a new record, so nothing of an earlier turn's (its cancel, its
    timer) can be taken for this one's."""

    def __init__(self, number: int, connection, prompt: str = PENDING):
        self.number = number
        #: The connection the turn's prompt goes to, and so its cancel too.
        self.connection = connection
        self.prompt = prompt  # PENDING … FINISHED
        self.stop = NOT_STOPPED  # NOT_STOPPED … CANCEL_FAILED
        #: With CANCEL_SENT: closes Copilot if it doesn't stop in time.
        self.timer: Optional[threading.Timer] = None


class _Chat:
    def __init__(self, native_id: str, cwd: str):
        self.native_id, self.cwd = native_id, cwd
        #: The current (or last) turn's record; none has run yet.
        self.turn = _Turn(0, None, FINISHED)
        #: Shared with every chat in the same real folder (_Folder); the
        #: runtime gives it the folder's own when it's opened.
        self.folder = _Folder()
        #: The connection this chat was opened (and safety-checked) on. A new
        #: Copilot process hasn't loaded it, so it must be opened again.
        self.connection = None
        self.mode = ""
        self.allow_all = ""
        self.busy = False
        self.turns = 0
        self.replies: List[list] = []
        #: The files the last turn changed, from its stretch of the log.
        self.changed_paths: tuple = ()
        self.reply_open = False
        self.requests: Dict[object, CopilotRequest] = {}
        self.queue: List[str] = []
        self.unsent: tuple = ()
        #: The unsent messages an update has already carried (_notify).
        self.unsent_told: tuple = ()
        #: Taken before _lock, while a state is made and handed to the
        #: window, so this chat's updates reach it in the order they were
        #: made (a finished turn's before the next one's).
        self.delivering = threading.RLock()
        self.problem = ""
        self.notice = ""
        self.outcome = ""
        #: The turn a Stop you pressed ended (CopilotChatState.stopped_turn).
        self.stopped_turn = ""
        self.activity = ""
        self.tools_started = 0
        self.edits_made = 0
        self.edit_calls = set()  # toolCallIds of edits not known to have worked
        self.started_at = 0.0
        self.loading = False
        self.context = (0, 0)
        #: Counts compactions (context use dropping sharply), as Codex's state
        #: does, so the window's context warning can be said again after one.
        self.context_epoch = 0
        self.log_offset = 0
        #: The log's size when the last turn began: billing is checked on
        #: what was written after it.
        self.billing_offset = 0
        #: Waiting messages taken back by a stop the person didn't ask for.
        self.held: tuple = ()
        #: The log's size when this app last finished with it (opened it, or
        #: ended a turn); anything another Copilot adds after shows there.
        self.log_end = 0
        #: Used by another Copilot since: open it again before sending.
        self.elsewhere = False
        #: The connection whose Copilot may have this chat open (it was
        #: created or loaded there), even if it isn't usable here now:
        #: Copilot won't load it again until it's closed there.
        self.open_on = None
        self.last_chunk_notice = 0.0
        #: Continue Here (#352): the earlier conversation, to go ahead of
        #: this chat's first message when that message is sent; kept until
        #: then, so a message that doesn't go doesn't lose it.
        self.preamble = ""
        #: The model Copilot uses for this chat, and the ones it offers
        #: ((value, label), …), from its configOptions.
        self.model = ""
        self.models: tuple = ()
        #: Counts each time the chat's settings are asked for whole (opened,
        #: or a setting switched), and which of those was last taken in: a
        #: reply older than one already taken in mustn't overwrite it. A
        #: switch that fails asks for nothing, so it never makes an earlier
        #: one's reply look old.
        self.settings_gen = 0
        self.settings_applied = 0
        #: Auto (copilot_folder): on only when you choose it, after a
        #: warning; the window keeps the choice for the chat.
        self.auto = False
        #: (number, summary) of the latest requests answered for you.
        self.auto_allowed: list = []
        self.auto_count = 0
        #: Every folder Copilot's shell may be in: the chat's, and each
        #: change of folder answered or allowed since Copilot started.
        self.locations: tuple = ()
        #: You allowed a command that may move Copilot's shell somewhere not
        #: followed: no command is answered for you after it.
        self.location_changed = False
        #: toolCallId -> (command, runs in the background), from the
        #: tool_call update Copilot sends just before each request. Only that
        #: update says a command runs in the background (mode async, detach,
        #: a shellId): the request leaves it out (probed against 1.0.105 for
        #: Kelly's review of 58c5f03). Such a command keeps running while
        #: later requests are checked, so it always asks.
        self.previews: dict = {}
        #: The folder's count of Auto's changes when each waiting request
        #: came: a command you allow clears ``edited`` only if it was asked
        #: after Auto's last edit, not one already waiting (Claude's review of
        #: the stricter Auto).
        self.asked_at: dict = {}
        #: Opened again on a new Copilot, so what Auto changed before isn't
        #: known: its rules ask once, saying so (REOPENED_ASKS). The chat's
        #: own, not its folder's (Claude's review: a folder-wide flag made a
        #: new chat there say it was opened again).
        self.reopened = False
        #: toolCallId -> the shell a call reads (read_powershell's shellId):
        #: only its own shell's exit counts (_note_exits).
        self.reads: dict = {}
        #: toolCallIds of commands that were answered (for you or by you),
        #: newest last: one that later turns out to run in the background
        #: stops commands being answered (Claude's review of the stricter Auto).
        self.answered_calls: dict = {}
        #: Something may be answered for you in this chat (Auto, a rule or a
        #: kept command), as last worked out: the window says when commands
        #: ask again only then.
        self.answering = False
        #: Your rules couldn't all be read when last looked at: commands ask.
        self.rules_broken = False

    @property
    def safe(self) -> bool:
        return self.mode in SAFE_MODES and self.allow_all == "off"

    # Read from the turn's record (_Turn), never kept beside it.
    @property
    def answered(self) -> bool:
        """Copilot is done with this turn's prompt: what's left (the billing
        check) is ours, so there's nothing for Stop to cancel."""
        return self.turn.prompt in (RETURNED, FINISHED)

    @property
    def stopping(self) -> bool:
        """This turn has been stopped (by you, or by this app)."""
        return self.turn.stop != NOT_STOPPED

    # The folder's shared state, as this chat sees it (_Folder).
    @property
    def edited(self) -> bool:
        return self.folder.edited

    @edited.setter
    def edited(self, value: bool) -> None:
        self.folder.edited = value

    @property
    def edit_seq(self) -> int:
        return self.folder.edit_seq

    @edit_seq.setter
    def edit_seq(self, value: int) -> None:
        self.folder.edit_seq = value

    @property
    def running(self) -> set:
        """toolCallIds of programs allowed in this folder, by any of its
        chats, that may still be running (_Folder.running)."""
        return self.folder.live()

    def started(self, call_id: str) -> None:
        self.folder.running[(self.native_id, call_id)] = self.connection

    def finished(self, call_id: str) -> None:
        self.folder.running.pop((self.native_id, call_id), None)
        self.folder.background.discard((self.native_id, call_id))

    def mark_background(self, call_id: str) -> None:
        """An answered command runs, or will run, in the background."""
        if (self.native_id, call_id) not in self.folder.running:
            self.started(call_id)
        self.folder.background.add((self.native_id, call_id))

    def backgrounded(self, call_id: str, shell: str) -> None:
        if (self.native_id, call_id) in self.folder.running:
            self.folder.shells[(self.native_id, shell)] = call_id
            self.folder.background.add((self.native_id, call_id))

    def shell_ended(self, shell: str) -> None:
        call_id = self.folder.shells.pop((self.native_id, shell), None)
        if call_id is not None:
            self.finished(call_id)

    def apply(self, settings: dict) -> None:
        self.mode, self.allow_all = settings["mode"], settings["allow_all"]

    def apply_models(self, options) -> None:
        """The model Copilot uses for this chat and the ones it offers, when
        ``options`` (configOptions) say."""
        found = _models(options)
        if found is not None:
            self.model, self.models = found


class CopilotChatRuntime:
    """Every Copilot chat this app runs, over one ``copilot --acp``.

    Locking: ``_lock`` guards chat state and is never held while waiting on
    Copilot, so the window's reads (ready, snapshot) never block on it.
    ``_connect_lock`` serialises starting Copilot.
    """

    def __init__(self, on_update: Callable[[CopilotChatState], None], *,
                 start: Optional[Callable] = None, sessions_dir: Optional[Path] = None,
                 billing_wait: float = BILLING_WAIT_SECONDS,
                 cancel_grace: float = CANCEL_GRACE_SECONDS,
                 find_hooks: Optional[Callable[[str], list]] = None,
                 rules: Optional[Callable[[], "copilot_folder.Rules"]] = None,
                 auto_ended: Optional[Callable[[str], None]] = None):
        self._on_update = on_update
        #: Your rules (copilot-rules.json), read again for each request so
        #: an edit to the file counts at once. None: no rules.
        self._rules = rules or (lambda: copilot_folder.Rules())
        #: Told when a chat leaves Auto by itself (Copilot left agent mode),
        #: so the choice kept for it can be put back.
        self._auto_ended = auto_ended
        #: Where an approving hook is defined for a folder (copilot_hooks).
        self._find_hooks = find_hooks or copilot_hooks.blocking_hooks
        self._start = start or platform_paths.start_copilot_acp
        self._sessions_dir = sessions_dir
        self._billing_wait = billing_wait
        self._cancel_grace = cancel_grace
        self._lock = threading.RLock()
        self._connect_lock = threading.Lock()
        self._connection: Optional[copilot_acp.AcpConnection] = None
        self._chats: Dict[str, _Chat] = {}
        #: Each real folder's shared state (_Folder), by _folder_key.
        self._folders: Dict[str, _Folder] = {}
        #: Commands you allowed for each chat (Allow for This Chat), exactly
        #: as Copilot wrote them; the window keeps them (keep_allowed).
        self._allowed_here: Dict[str, frozenset] = {}
        #: Latched for every chat when billing can't be confirmed.
        self._halted = ""
        #: Chats this runtime may reopen: ones it created, and ones the
        #: window says The Chat Place owns (adopt), and only if Copilot also
        #: recorded this app as their client.
        self._owned: set = set()
        #: The models Copilot last offered a chat here, for a new one.
        self._last_models: tuple = ()
        self._closed = False
        #: The Copilot Restart Copilot closed: its chats don't each say so.
        self._restarted = None

    # -- the connection ------------------------------------------------------

    def _connect(self) -> copilot_acp.AcpConnection:
        try:
            return self._connect_once()
        except copilot_acp.AcpError as exc:
            raise CopilotChatError(str(exc)) from None
        except OSError as exc:
            # Starting it: not installed, or the system refused. Only our own
            # words are shown, never the system's, which may hold paths.
            raise CopilotChatError(
                str(exc) if str(exc) == platform_paths.COPILOT_MISSING
                else "GitHub Copilot CLI couldn't be started. Try again, or restart "
                     "The Chat Place.") from None

    def _connect_once(self) -> copilot_acp.AcpConnection:
        with self._connect_lock:
            with self._lock:
                if self._closed:
                    raise CopilotChatError("The Chat Place is closing.")
                current = self._connection
            if current is not None and not current.closed:
                return current
            if current is not None:
                current.close()  # its process too: never leave one running
            holder = []
            connection = copilot_acp.connect(
                self._start(),
                lambda method, params: self._on_notification(holder[0], method, params),
                lambda rid, method, params: self._on_request(holder[0], rid, method, params),
                lambda: self._on_closed(holder[0]) if holder else None)
            holder.append(connection)
            # Copilot has answered, so any launcher has started it, and no
            # tool of a turn has run yet: this is who's ours (#463).
            members = getattr(getattr(connection, "_process", None), "tree", None)
            connection.own_pids = members.members() if members is not None else frozenset()
            with self._lock:
                if self._closed:
                    connection.close()
                    raise CopilotChatError("The Chat Place is closing.")
                self._connection = connection
            return connection

    def _on_closed(self, connection) -> None:
        """Copilot exited: every chat open on it says so (not ready any more).
        Not when The Chat Place itself is closing it."""
        with self._lock:
            if self._closed:
                return
            chats = [c for c in self._chats.values() if c.connection is connection]
            for chat in chats:
                if not chat.busy and not chat.notice and connection is not self._restarted:
                    chat.notice = "Copilot stopped; open this chat again to send to it."
        for chat in chats:
            self._notify(chat)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            connection, self._connection = self._connection, None
            for chat in self._chats.values():
                if chat.turn.timer is not None:
                    chat.turn.timer.cancel()
        if connection is not None:
            connection.close()

    def restart_warning(self, native_id: str) -> str:
        """What Restart Copilot would end that you might want, in words, with
        the question to ask, or "": a turn in this chat, or a turn or a
        program in any other. (This chat's own program is what it's for.)"""
        with self._lock:
            connection = self._connection
            if connection is None or connection.closed:
                return ""
            active = {chat.native_id for chat in self._chats.values()
                      if chat.busy and chat.connection is connection}
            for folder in self._folder_states():
                active |= {chat for (chat, _call), runs_under in folder.running.items()
                           if runs_under is connection}
            own_turn = native_id in {chat.native_id for chat in self._chats.values()
                                     if chat.busy and chat.connection is connection}
            others = len(active - {native_id})
        said = []
        if own_turn:
            said.append("This chat is running a turn.")
        if others:
            said.append(f"{others} other Copilot "
                        + ("chat is" if others == 1 else "chats are")
                        + " running a turn or a program.")
        if not said:
            return ""
        return (" ".join(said) + " Restarting Copilot ends them, and what they were doing isn't "
                "picked up again. Restart it anyway?")

    def _folder_states(self) -> list:
        """Every _Folder in use (with _lock held)."""
        found = {id(folder): folder for folder in self._folders.values()}
        found.update((id(chat.folder), chat.folder) for chat in self._chats.values())
        return list(found.values())

    def restart(self) -> bool:
        """Restart Copilot, in Chat Permissions: stop its process, which ends
        everything it runs, and clear what that leaves stuck: a shell that may
        have moved, and programs still counted as running, which nothing else
        can end (Kelly's review of 5d378b4). The next chat opened starts it
        again, in that chat's own folder. Whether it was running. Waits for it
        to close, so call it off the UI thread."""
        with self._connect_lock:
            with self._lock:
                if self._closed:
                    return False
                connection, self._connection = self._connection, None
                self._restarted = connection
            running = connection is not None and not connection.closed
            if connection is not None:
                connection.close()
            # Turns on it end by themselves now; a chat can't be opened again
            # until they have.
            deadline = time.monotonic() + RESTART_WAIT_SECONDS
            while time.monotonic() < deadline:
                with self._lock:
                    if not any(chat.busy and chat.connection is connection
                               for chat in self._chats.values()):
                        break
                time.sleep(0.02)
            with self._lock:
                # After it's closed: nothing it sent can undo this.
                for folder in self._folder_states():
                    folder.running, folder.background, folder.shells = {}, set(), {}
                chats = list(self._chats.values())
                for chat in chats:
                    chat.location_changed, chat.locations = False, ()
                    chat.previews, chat.reads, chat.answered_calls = {}, {}, {}
        for chat in chats:
            self._notify(chat)
        return running

    def _hooks_refusal(self, cwd: str) -> str:
        """Why nothing may be sent in ``cwd`` because of a hook, or ""
        (reads files: never with _lock held)."""
        try:
            return hooks_refusal(self._find_hooks(cwd))
        except copilot_hooks.CantCheck as exc:
            return (f"The Chat Place couldn't check all of Copilot's hooks ({exc}): a file there "
                    "can't be read, or there are too many files to look through. Until that's "
                    "sorted out, it won't send to Copilot in this folder; use Copilot CLI here "
                    "instead.")
        except Exception:  # noqa: BLE001 - a check that fails refuses
            return ("The Chat Place couldn't check Copilot's hooks, so it won't send to "
                    "Copilot now.")

    @staticmethod
    def _is_own(connection):
        """Whether a process is this app's Copilot on ``connection``: the one
        it started, or one running with it when Copilot first answered, since
        a launcher keeps the real Copilot as its child (#463). A Copilot that
        a tool started later, in the same tree, can hold a chat like any other."""
        server = getattr(connection, "_process", None)
        started = getattr(getattr(server, "process", None), "pid", None)
        members = getattr(getattr(server, "tree", None), "members", None)
        recorded = getattr(connection, "own_pids", frozenset())
        return lambda pid: pid == started or (
            pid in recorded and members is not None and pid in members())

    def _events(self, native_id: str) -> Path:
        return (self._sessions_dir or platform_paths.copilot_sessions_dir()) / native_id / EVENTS_FILE

    # -- opening chats -------------------------------------------------------

    def create(self, cwd: str, model: str = "", mode: str = "") -> str:
        """A new Copilot chat in ``cwd``; its native id. No prompt is sent.
        Starts Copilot if needed and waits up to a minute for it, so call it
        off the UI thread. ``model``: switch to it before anything is sent,
        if Copilot offers it; if it can't, the chat says so and keeps
        Copilot's own. ``mode``: agent or plan mode, switched to before
        anything is sent if Copilot starts the chat in another; unless Copilot
        confirms it, nothing is sent (PLAN_NOT_SET, AGENT_NOT_SET)."""
        _check_folder(cwd)
        refusal = self._hooks_refusal(cwd)
        if refusal:
            raise CopilotChatError(refusal)
        connection = self._connect()
        try:
            result = connection.request("session/new", {"cwd": cwd, "mcpServers": []})
        except copilot_acp.AcpError as exc:
            raise CopilotChatError(str(exc)) from None
        native_id = result.get("sessionId")
        if not isinstance(native_id, str) or not platform_paths.is_safe_id(native_id):
            raise CopilotChatError("Copilot didn't start a chat.")
        chat = _Chat(native_id, cwd)
        key = _folder_key(cwd)
        with self._lock:
            chat.folder = self._folder_at(key)
        chat.apply(_settings(result.get("configOptions")))
        chat.apply_models(result.get("configOptions"))
        self._seen_models(chat)
        chat.connection = chat.open_on = connection
        chat.log_end = _whole_lines_end(self._events(native_id))
        with self._lock:
            self._chats[native_id] = chat
            self._owned.add(native_id)
            if mode and mode != chat.mode:
                # Blocked from the start, not after the switch: until Copilot
                # confirms the mode, nothing may be sent in the other (#424).
                chat.problem = PLAN_NOT_SET if mode == PLAN_MODE else AGENT_NOT_SET
        if model and model != chat.model:
            try:
                self.set_model(native_id, model)
            except CopilotChatError:
                with self._lock:
                    chat.notice = ("Copilot couldn't switch this chat to the model chosen, so it "
                                   "uses Copilot's own. Chat, Chat Settings, Change Model chooses another.")
        if mode and mode != chat.mode:
            # Only the mode Copilot reports counts: the problem set above is
            # cleared when a reply taken in names the mode asked for. A
            # refusal, or a reply naming another mode or none, leaves it. A
            # reply dropped as stale leaves it unless the chat is in the mode
            # asked for by then all the same, so nothing is sent in another
            # mode until it's switched (#424).
            try:
                self.set_mode(native_id, mode)
            except CopilotChatError:
                pass
        self._notify(chat)
        return native_id

    def _folder_of(self, cwd: str) -> _Folder:
        """The state every chat in the same real folder shares (_Folder)."""
        key = _folder_key(cwd)
        with self._lock:
            return self._folder_at(key)

    def _folder_at(self, key: str) -> _Folder:
        """The _Folder for a key (_folder_key), with _lock held. A new one
        starts edited if a folder inside it or holding it is (Kelly's review
        of 9064712: a chat opened in proj\\sub after an Auto edit in proj)."""
        found = self._folders.get(key)
        if found is None:
            found = self._folders[key] = _Folder(key)
            found.edited = any(other.edited for other in self._related_to(found))
        return found

    def _related(self, chat) -> list:
        return self._related_to(chat.folder)

    def _related_to(self, folder_state) -> list:
        """The chat's folder and every folder of another chat inside it or
        holding it: an Auto edit in proj/sub changes what a program allowed
        in proj runs, and the other way round (Claude's review of
        the round answering Kelly's review of 8345ddd)."""
        mine = folder_state.key
        found = [folder_state]
        for key, folder in self._folders.items():
            if folder is folder_state or not mine or not key:
                continue
            if (key.startswith(mine.rstrip(os.sep) + os.sep)
                    or mine.startswith(key.rstrip(os.sep) + os.sep)):
                found.append(folder)
        return found

    def set_auto(self, native_id: str, on: bool) -> None:
        """Turn Auto on or off for one chat (copilot_folder). Only in agent
        mode, and never where an organisation manages Copilot."""
        with self._lock:
            chat = self._chats.get(native_id)
            if chat is None:
                raise CopilotChatError("This Copilot chat isn't open here.")
            if on and chat.mode != AGENT_MODE:
                raise CopilotChatError("Copilot isn't in agent mode in this chat, so it can't "
                                       "be in Auto. Choose Auto again once it is.")
        if on and copilot_managed():
            raise CopilotChatError(MANAGED)
        if on and copilot_folder.folder_too_broad(chat.cwd):
            raise CopilotChatError(TOO_BROAD)
        with self._lock:
            chat.auto = bool(on)
        self._notify(chat)

    def allowed_here(self, native_id: str) -> frozenset:
        """The commands allowed for a chat now (keep_allowed)."""
        with self._lock:
            return self._allowed_here.get(native_id, frozenset())

    def keep_allowed(self, native_id: str, commands) -> None:
        """The commands allowed for this chat (Allow for This Chat), as the
        window keeps them: all of them, replacing any before."""
        with self._lock:
            self._allowed_here[native_id] = frozenset(
                c for c in commands if isinstance(c, str) and c)

    def _policy(self, chat: "_Chat") -> "copilot_folder.Policy":
        """What may be answered for you in a chat: nothing where an
        organisation manages Copilot (MANAGED). Reads the disk and the
        registry: call it with no lock held."""
        if copilot_managed():
            return copilot_folder.Policy()
        rules = self._read_rules()
        with self._lock:
            # A rules file that can't be used is said once a run, in the chat
            # it was found in, not only in Chat Permissions: one typo makes
            # every command ask (Kelly's review of 58c5f03). Said again if it
            # breaks again after being fixed.
            problem = rules.problem
            said = bool(problem) and problem != getattr(self, "_rules_said", "")
            if said:
                text = RULES_PROBLEM.format(problem=problem)
                chat.notice = f"{chat.notice} {text}" if chat.notice else text
            self._rules_said = problem
            chat.rules_broken = not rules.can_answer_commands
            auto, exact = chat.auto, self._allowed_here.get(chat.native_id, frozenset())
            policy = copilot_folder.Policy(auto=auto, allow=rules.allow, ask=rules.ask,
                                           exact=exact, unusable=rules.unusable,
                                           commands=rules.can_answer_commands)
            chat.answering = policy.any
        if said:
            self._notify(chat)  # said now, not only with the next change
        return policy

    def _read_rules(self) -> "copilot_folder.Rules":
        try:
            return self._rules()
        except Exception:  # noqa: BLE001 - unreadable rules: every command asks
            return copilot_folder.Rules(problem="couldn't be read")

    def chat_candidate(self, native_id: str, request_id) -> str:
        """The command a waiting request would keep with Allow for This
        Chat, or "" if it can't be kept (copilot_folder.chat_candidate)."""
        with self._lock:
            chat = self._chats.get(native_id)
            request = chat.requests.get(request_id) if chat else None
            if request is None or request.method != COMMAND or request.too_long:
                return ""
            if chat.mode != AGENT_MODE or chat.location_changed:
                return ""
            folder, places = chat.cwd, chat.locations or (chat.cwd,)
        if copilot_managed():
            return ""
        return copilot_folder.chat_candidate(request.command, folder, self._policy(chat), places)

    def set_mode(self, native_id: str, mode: str) -> str:
        """Switch a chat between agent and plan mode (Copilot's Shift+Tab).
        Only those two: autopilot is never asked for. The mode Copilot then
        reports for the chat, which may not be the one asked for: only a
        reply that names it counts. A switch to it clears a mode problem
        (PLAN_NOT_SET, MODE_NOT_KEPT). Waits for Copilot, so call it off the
        UI thread."""
        if mode not in SAFE_MODES:
            raise CopilotChatError("The Chat Place only switches Copilot between agent and plan "
                                   "mode.")
        self._set_option(native_id, "mode", mode, "Copilot couldn't switch modes.")
        with self._lock:
            chat = self._chats.get(native_id)
            if chat is None:
                return ""
            # _set_option clears a mode problem as it takes in the reply that
            # confirms the mode; this only catches a reply it dropped as
            # stale while the chat is in that mode all the same.
            cleared = chat.mode == mode and chat.problem in MODE_PROBLEMS
            if cleared:
                chat.problem = ""
            recorded = chat.mode
        if cleared:
            self._notify(chat)
        return recorded

    def add_notice(self, native_id: str, text: str) -> None:
        """Give a chat a notice from outside the runtime (the provider's
        saved modes, #424); the window says it as it says the runtime's."""
        with self._lock:
            chat = self._chats.get(native_id)
            if chat is None:
                return
            # Added to what the chat says already (a model Copilot refused,
            # say), never in place of it.
            if chat.notice and text not in chat.notice:
                chat.notice = f"{chat.notice} {text}"
            elif not chat.notice:
                chat.notice = text
        self._notify(chat)

    def adopt(self, native_id: str) -> None:
        """Let prepare() reopen a chat The Chat Place started in an earlier
        run. The caller must have checked its own record of owned chats."""
        if platform_paths.is_safe_id(native_id):
            with self._lock:
                self._owned.add(native_id)

    def ready(self, native_id: str) -> bool:
        """Open on the running Copilot and safe to send to; no I/O."""
        with self._lock:
            chat = self._chats.get(native_id)
            return (chat is not None and chat.safe and not chat.loading and not chat.problem
                    and not chat.elsewhere and not self._halted and chat.connection is not None
                    and chat.connection is self._connection and not chat.connection.closed)

    def models(self) -> tuple:
        """The models Copilot last offered a chat here ((value, label), …):
        what a new chat can start with. Empty until a chat has been opened."""
        with self._lock:
            return self._last_models

    def _seen_models(self, chat: _Chat) -> None:
        """Keep the list a chat was offered for the next new chat. Call
        with _lock held, or before the chat is shared."""
        if chat.models:
            self._last_models = chat.models

    def set_model(self, native_id: str, model: str) -> None:
        """Switch a chat to ``model``, one Copilot offers it, from its next
        turn. Waits for Copilot, so call it off the UI thread."""
        self._set_option(native_id, "model", model, "Copilot couldn't switch to that model.")

    def _set_option(self, native_id: str, config_id: str, value: str, refused: str) -> None:
        """Set one of a chat's configOptions (``session/set_config_option``)
        and take in the whole set Copilot replies with. ``refused`` is said if
        Copilot says no. A reply older than a later switch or reopen whose
        reply has already been taken in is ignored (a config_option_update
        notification doesn't count as either). Waits for Copilot, so call it
        off the UI thread."""
        with self._lock:
            chat = self._chats.get(native_id)
            if chat is None or chat.connection is None or chat.connection.closed or chat.loading:
                raise CopilotChatError("This Copilot chat isn't open here yet. Select it, wait "
                                       "until it's ready, then try again.")
            if config_id == "model" and value not in dict(chat.models):
                raise CopilotChatError("Copilot doesn't offer that model for this chat.")
            connection = chat.connection
            chat.settings_gen += 1
            generation = chat.settings_gen
        try:
            result = connection.request("session/set_config_option", {
                "sessionId": native_id, "configId": config_id, "value": value})
        except copilot_acp.AcpError:
            raise CopilotChatError(refused) from None
        options = result.get("configOptions") if isinstance(result, dict) else None
        present = {option.get("id") for option in options if isinstance(option, dict)
                   } if isinstance(options, list) else set()
        unsafe_turn = False
        with self._lock:
            if (self._chats.get(native_id) is not chat or chat.loading
                    or chat.connection is not connection
                    or generation <= chat.settings_applied):
                # Closed, or opened again or switched again (and that reply
                # taken in) while Copilot answered: what this reply says is
                # older than what the chat has now.
                return
            chat.settings_applied = generation
            settings = _settings(options)
            # Each setting the reply names counts, unsafe ones included; one
            # it leaves out is left as it was, never read as safe or unsafe.
            if "mode" in present:
                chat.mode = settings["mode"]
                if config_id == "mode" and chat.mode == value and chat.problem in MODE_PROBLEMS:
                    # Confirmed: cleared before the update below goes out,
                    # so the window never hears the mode asked for together
                    # with the problem it clears (#424).
                    chat.problem = ""
            if "allow_all" in present:
                chat.allow_all = settings["allow_all"]
            if _models(options) is not None:
                chat.apply_models(options)
                self._seen_models(chat)
            # It said yes: the switched setting has the value asked for, even
            # if the reply leaves it out.
            # Only the model: a safety setting Copilot didn't report is
            # never assumed.
            if config_id == "model" and config_id not in present:
                chat.model = value
            # As for a config_option_update: a turn running when Copilot stops
            # asking before it acts is stopped.
            unsafe_turn = chat.busy and not chat.safe and not chat.stopping
            if unsafe_turn:
                chat.notice = ("Copilot stopped asking before it acts, so The Chat Place "
                               "stopped this turn.")
        if unsafe_turn:
            self.stop(native_id, hold=True)
        self._notify(chat)

    def prepare(self, native_id: str, cwd: str, mode: str = "") -> None:
        """Open a saved chat on the running Copilot so it can be sent to.
        Copilot replays its history while it loads; that is history, not new
        replies. ``mode``: the mode last chosen for it here; if Copilot
        reopens it in another, it's switched back, and if that fails nothing
        is sent (MODE_NOT_KEPT).

        Only a chat The Chat Place started: Copilot records which client
        made a session, and one made in a terminal or another app stays
        read-only here, as other apps' chats do (CLAUDE.md). The window
        also checks its own record of the chats it owns before calling this.

        Waits for Copilot to start and replay the chat (up to five minutes),
        so call it off the UI thread.
        """
        if not platform_paths.is_safe_id(native_id):
            raise CopilotChatError("That isn't a Copilot chat.")
        _check_folder(cwd)
        if self.ready(native_id):
            return
        with self._lock:
            owned = native_id in self._owned
        if not owned or client_of(self._events(native_id).parent) != OWN_CLIENT:
            raise CopilotChatError("This Copilot chat was started outside The Chat Place, "
                                   "so it can only be read here.")
        refusal = self._hooks_refusal(cwd)
        if refusal:
            raise CopilotChatError(refusal)
        connection = self._connect()
        if locked_elsewhere(self._events(native_id).parent, self._is_own(connection)):
            raise CopilotChatError(IN_USE)
        before = _whole_lines_end(self._events(native_id))
        key = _folder_key(cwd)  # reads the disk: not with the lock held
        with self._lock:
            chat = self._chats.get(native_id)
            if chat is None:
                chat = _Chat(native_id, cwd)
                chat.folder = self._folder_at(key)
            if chat.busy:
                raise CopilotChatError("This Copilot chat is still finishing a turn.")
            if chat.loading:
                raise CopilotChatError("This Copilot chat is still opening.")
            # Copilot won't load a chat it already has open (1.0.103), as it
            # is after use elsewhere or a problem: it's closed there first,
            # so what's loaded is what's in the log now.
            open_here = chat.open_on is connection
            if not open_here:
                # A Copilot process it wasn't open on starts it a new shell,
                # in the chat's folder: where an earlier command may have
                # moved the old one no longer matters (copilot_folder).
                chat.location_changed, chat.locations = False, ()
                # Its programs ended with the Copilot it ran in.
                chat.folder.running = {entry: conn for entry, conn
                                       in chat.folder.running.items()
                                       if entry[0] != chat.native_id}
                chat.folder.background = {entry for entry in chat.folder.background
                                          if entry[0] != chat.native_id}
                chat.folder.shells = {entry: call for entry, call in chat.folder.shells.items()
                                      if entry[0] != chat.native_id}
                # What Auto changed before isn't kept: your rules and kept
                # commands ask once in a chat opened again (Claude's review of
                # the stricter Auto), saying why (REOPENED_ASKS), not that Auto
                # changed something (Kelly's review of 9064712).
                chat.reopened = True
            chat.loading, chat.connection, chat.open_on = True, connection, connection
            self._chats[native_id] = chat
        if open_here:
            try:
                connection.request("session/close", {"sessionId": native_id})
            except copilot_acp.AcpError:
                pass  # not open after all, or this Copilot can't close: the load says
        try:
            result = connection.request("session/load", {
                "sessionId": native_id, "cwd": cwd, "mcpServers": []},
                timeout=copilot_acp.LOAD_SECONDS)
        except Exception as exc:
            with self._lock:
                # It may yet have opened (a late answer), so open_on stays.
                chat.loading, chat.connection = False, None
            if isinstance(exc, copilot_acp.AcpError):
                raise CopilotChatError(str(exc)) from None
            raise
        log_end = _whole_lines_end(self._events(native_id))  # first: nothing after it goes unread
        kinds = usage_kinds(self._events(native_id), chat.billing_offset)
        in_use = any(data_.get("alreadyInUse") is True for _kind, data_ in
                     log_events(self._events(native_id), before, ("session.resume",), log_end))
        with self._lock:
            chat.loading = False
            if in_use:
                chat.elsewhere = True  # open here, but not to be sent to
            else:
                chat.elsewhere, chat.log_end = False, log_end
                chat.notice = ""  # opened again: "open it again" no longer applies
            chat.apply(_settings(result.get("configOptions")))
            chat.apply_models(result.get("configOptions"))
            chat.settings_gen += 1
            # A reopen supersedes every switch asked for before it.
            chat.settings_applied = chat.settings_gen
            self._seen_models(chat)
            if (chat.problem and chat.problem != HOOK_ANSWERED
                    and chat.problem not in MODE_PROBLEMS and not self._halted
                    and kinds and all(k == "copilot" for k in kinds)):
                chat.problem = ""  # the late record has arrived, and it's Copilot's
            if mode in SAFE_MODES:
                # A problem it has already (PLAN_NOT_SET, say) blocks it as
                # well, and is kept: it says more.
                if chat.mode != mode and not chat.problem:
                    # Blocked now, under the lock that ends loading: while
                    # _keep_mode waits on Copilot to switch it back, ready()
                    # and send() must not see a chat in the wrong mode (#424).
                    chat.problem = MODE_NOT_KEPT
                elif chat.mode == mode and chat.problem in MODE_PROBLEMS:
                    chat.problem = ""  # Copilot reopened it in the mode chosen
            late_elsewhere = any(k != "copilot" for k in kinds)
        if late_elsewhere:
            self._halt()
        if in_use:
            raise CopilotChatError(IN_USE)
        if mode in SAFE_MODES:
            self._keep_mode(chat, mode)
        self._notify(chat)

    def _keep_mode(self, chat: _Chat, mode: str) -> None:
        """Put a chat opened again back in the mode chosen for it: Copilot's
        session/load reports a mode of its own, which needn't be the one the
        chat had (unverified against real Copilot, #424). prepare() has
        already blocked it (MODE_NOT_KEPT); set_mode clears that only if
        Copilot confirms the mode, so nothing is sent until the chat is in it
        or the mode is chosen again."""
        with self._lock:
            if chat.mode == mode:
                return
        try:
            self.set_mode(chat.native_id, mode)
        except CopilotChatError:
            pass

    # -- sending -------------------------------------------------------------

    def _refusal(self, chat: Optional[_Chat]) -> str:
        """Why this chat can't send now, or "" (call with _lock held)."""
        if self._halted:
            return self._halted
        if chat is None or chat.loading or chat.connection is None:
            return "This Copilot chat isn't open here yet."
        if chat.connection is not self._connection or chat.connection.closed:
            return "Copilot restarted; open this chat again to send to it."
        if chat.problem:
            return chat.problem
        if chat.elsewhere:
            return ("This Copilot chat was used outside The Chat Place since it was opened "
                    "here. Open it again to carry on.")
        if not chat.safe:
            return ("Copilot isn't set to ask before it acts in this chat "
                    "(agent or plan mode, with allow-all off), so nothing was sent.")
        return ""

    def set_preamble(self, native_id: str, text: str) -> None:
        """Continue Here (#352): ``text`` goes ahead of the chat's next
        message, once, as that message is sent. Only The Chat Place makes
        it, so it's never taken for a command: the "/" check is on what
        you type."""
        with self._lock:
            chat = self._chats.get(native_id)
            if chat is None:
                raise CopilotChatError("This Copilot chat isn't open here.")
            chat.preamble = text

    def send(self, native_id: str, text: str) -> bool:
        """Send now, or queue behind the running turn; True if queued.
        Reads Copilot's settings and the chat's log first, so call it off
        the UI thread."""
        try:
            return self._send(native_id, text)
        except CopilotChatError as error:
            # A refused first message of a Continue Here copy (#352): say
            # the conversation so far is still waiting, as a turn that
            # didn't go does.
            with self._lock:
                chat = self._chats.get(native_id)
                # Not while a turn runs: the history is going with it.
                waiting = bool(chat is not None and chat.preamble and not chat.busy)
            if waiting and PREAMBLE_WAITING not in str(error):
                raise CopilotChatError(f"{error} {PREAMBLE_WAITING}") from None
            raise

    def _send(self, native_id: str, text: str) -> bool:
        if not isinstance(text, str) or not text.strip():
            raise CopilotChatError("There's nothing to send.")
        if len(text) > MAX_MESSAGE_CHARS:
            raise CopilotChatError("That message is too long to send to Copilot; "
                                   "shorten it or put the long part in a file.")
        with self._lock:
            chat = self._chats.get(native_id)
            preamble = chat.preamble if chat is not None and not chat.busy else ""
        if preamble and len(preamble) + len(text) > MAX_MESSAGE_CHARS:
            raise CopilotChatError(_too_long_with(preamble))
        if _visible_start(text).startswith("/"):
            raise CopilotChatError("Copilot commands starting with / can't be sent from "
                                   "The Chat Place: some of them turn off its permission prompts.")
        with self._lock:
            chat = self._chats.get(native_id)
            cwd, busy = (chat.cwd, chat.busy) if chat else ("", False)
            log_end, turns = (chat.log_end, chat.turns) if chat else (0, 0)
        # Files are read with no lock held. While a turn runs its own
        # messages are in the log, so the end of the turn checks instead.
        hooks = self._hooks_refusal(cwd) if chat else ""
        events = log_events(self._events(native_id), log_end, _ELSEWHERE_EVENTS,
                            _whole_lines_end(self._events(native_id))) if chat and not busy else []
        elsewhere = (any(kind == "session.resume" for kind, _ in events) or _prompts(events) > 0
                     or bool(chat and not busy
                             and _whole_lines_end(self._events(native_id)) < log_end))
        # Only for a chat open on this app's current Copilot: otherwise the
        # refusal below says it isn't open here, which is the truer reason.
        current = chat is not None and chat.connection is not None \
            and chat.connection is self._connection
        open_elsewhere = bool(current and not busy and locked_elsewhere(
            self._events(native_id).parent, self._is_own(chat.connection)))
        with self._lock:
            # Only if no turn of this app's began meanwhile (its own message
            # would be in the log too).
            if ((elsewhere or open_elsewhere) and not chat.busy and chat.turns == turns
                    and chat.log_end == log_end):
                chat.elsewhere = True
            if open_elsewhere and chat.elsewhere:
                raise CopilotChatError(IN_USE)
            refusal = self._refusal(chat) or hooks
            if refusal:
                raise CopilotChatError(refusal)
            if chat.busy:
                if (len(chat.queue) >= MAX_QUEUED
                        or sum(map(len, chat.queue)) + len(text) > MAX_QUEUED_CHARS):
                    raise CopilotChatError("Too many messages are waiting; wait for this turn.")
                chat.queue.append(text)
                queued = True
            else:
                if chat.preamble and len(chat.preamble) + len(text) > MAX_MESSAGE_CHARS:
                    raise CopilotChatError(_too_long_with(chat.preamble))
                self._begin(chat, text)
                queued = False
        self._notify(chat)
        return queued

    def _begin(self, chat: _Chat, text: str, start: bool = True) -> threading.Thread:
        """Start a turn (with _lock held, after _refusal said yes). With
        ``start`` off, the caller starts the returned thread, once it has
        said the previous turn ended."""
        chat.busy, chat.outcome, chat.notice = True, "inProgress", ""
        chat.turns += 1
        chat.turn = _Turn(chat.turns, chat.connection)  # PENDING, not stopped
        chat.started_at = time.monotonic()
        chat.reply_open = False
        chat.replies = []  # this turn's replies, as Codex's state has
        chat.tools_started = chat.edits_made = 0
        chat.edit_calls = set()
        chat.changed_paths = ()
        chat.unsent = ()
        # Billing is checked on what this turn adds to the log, never on an
        # earlier turn's record.
        # From where the last check stopped, not the log's size now:
        # whatever another Copilot wrote in between is in this turn's
        # stretch, and seen when it ends (Kelly, #364).
        chat.log_offset = chat.log_end
        # Billing, though, only on what this turn adds: a record our own
        # Copilot wrote after the last check mustn't vouch for this turn.
        chat.billing_offset = _size(self._events(chat.native_id))
        thread = threading.Thread(target=self._run_turn, args=(chat, chat.connection, text),
                                  daemon=True, name="copilot-turn")
        if start:
            thread.start()
        return thread

    def _run_turn(self, chat: _Chat, connection, text: str) -> None:
        outcome = "failed"
        not_sent = ()
        pending, refused = None, None
        with self._lock:
            turn = chat.turn
            # Decided and queued in one locked step, the step Stop reads the
            # turn in (#758): a Stop either comes first and holds the prompt
            # back (HELD_BACK: stopped since _begin, it goes back unsent,
            # never to Copilot), or finds it QUEUED and sends its own cancel,
            # which then reaches Copilot after it (#372), or finds it
            # NOT_QUEUED, with nothing to cancel. Queuing never waits on
            # Copilot (copilot_acp.begin), so the lock is held only a moment.
            held_back = turn.prompt == HELD_BACK
            preamble = chat.preamble
            if not held_back:
                try:
                    pending = connection.begin(
                        "session/prompt", {"sessionId": chat.native_id,
                                           "prompt": [{"type": "text", "text": preamble + text}]})
                except Exception as exc:  # noqa: BLE001 - raised below, where it's said
                    turn.prompt, refused = NOT_QUEUED, exc
                else:
                    turn.prompt = QUEUED
                    if preamble and chat.preamble is preamble:
                        chat.preamble = ""  # gone with this prompt
        if held_back:
            not_sent = (text,)
        try:
            if refused is not None:
                raise refused
            result = {"stopReason": "cancelled"} if held_back else pending.result(None)
            reason = result.get("stopReason")
            outcome = {"end_turn": "completed", "cancelled": "interrupted"}.get(reason, "failed")
            if outcome == "failed":
                with self._lock:
                    chat.notice = ("Copilot ended this turn early (it refused, or reached a "
                                   "limit). Messages waiting after it weren't sent.")
        except copilot_acp.AcpNotSent:
            # It never left (too many requests waiting, or Copilot closed after
            # the checks): Copilot can't have seen it, so it comes back unsent.
            not_sent = (text,)
            with self._lock:
                chat.notice = chat.notice or "Copilot couldn't take your message, so it wasn't sent."
        except copilot_acp.AcpAuthRequired:
            # A sign-in that stopped working: say what to do (#391). The
            # message isn't given back, since Copilot may have recorded or
            # even acted on it first; ones still waiting come back unsent.
            # This deliberately replaces an earlier notice: signing in is
            # what the person has to do next.
            with self._lock:
                chat.notice = copilot_acp.NOT_SIGNED_IN_SENT
        except Exception:  # noqa: BLE001 - the reason shown is ours, not Copilot's
            with self._lock:
                # A more particular reason (Stop ignored, say) is kept.
                chat.notice = chat.notice or ("Copilot stopped before finishing. Your message "
                                              "wasn't sent again.")
        with self._lock:
            # Copilot is done with this turn (or never had it): a Stop from
            # here on has nothing to cancel, and must not start the timer
            # that closes Copilot.
            turn.prompt = RETURNED
            if turn.timer is not None:
                turn.timer.cancel()  # it stopped in time
                turn.timer = None
        self._notify(chat)  # the window knows Stop has nothing left to cancel
        try:
            self._check_billing(chat, outcome)
        except Exception:  # noqa: BLE001 - an unreadable log is a failed check
            self._halt()
        # What else this turn's stretch of the log shows: another Copilot
        # using the chat at the same time, or a hook answering for the person.
        events_path = self._events(chat.native_id)
        log_end, hook_ran, hooks, changed = chat.log_end, False, "", ()
        finished, following = None, None
        try:
            log_end = _whole_lines_end(events_path)  # first: nothing after it goes unread
            events = log_events(events_path, chat.log_offset,
                                _ELSEWHERE_EVENTS + ("hook.start", "tool.execution_complete"),
                                log_end)
            # Copilot writes a reopened chat's session.resume when its first
            # prompt arrives, so this app's own reopening shows here too; one
            # from another Copilot, while this one has the chat open, says
            # alreadyInUse (as Copilot 1.0.103 does).
            elsewhere = (any(kind == "session.resume" and data_.get("alreadyInUse") is True
                             for kind, data_ in events)
                         # Ours is one of them, unless it never reached Copilot.
                         or _prompts(events) > (0 if not_sent else 1))
            hook_ran = _hook_ran(events)
            changed = _edited_paths(events, events_path.parent)
            hooks = self._hooks_refusal(chat.cwd)
            # Before a queued message goes: is another Copilot holding the chat
            # now? And a log shorter than the last check means it was replaced.
            elsewhere = (elsewhere or log_end < chat.log_end
                         or locked_elsewhere(events_path.parent, self._is_own(connection)))
        except Exception:  # noqa: BLE001 - a check that fails must not leave the chat busy
            elsewhere = True
        chat.delivering.acquire()  # released once the finished turn is handed over
        with self._lock:
            chat.log_end = log_end
            chat.changed_paths = changed
            if elsewhere:
                chat.elsewhere = True
            if hook_ran:
                chat.problem = HOOK_ANSWERED
            chat.busy, chat.outcome, chat.activity = False, outcome, ""
            turn.prompt = FINISHED  # with busy, in the same step
            if chat.preamble and PREAMBLE_WAITING not in chat.notice:
                # Continue Here's history didn't go: it waits, in memory only.
                chat.notice = f"{chat.notice} {PREAMBLE_WAITING}".strip()
            chat.requests.clear()
            chat.notice = _without_asks(chat.notice)  # nothing waits now
            held, chat.held = chat.held, ()
            refusal = self._refusal(chat) or hooks
            if outcome != "completed" or refusal or held:
                # Never carry on with queued messages after a stop, a failure,
                # or a change that means Copilot won't ask first: they go back
                # to the person, unsent. That includes a turn that ended as if
                # nothing happened after an automatic stop held messages back
                # (Copilot can finish the turn despite the cancel).
                chat.unsent, chat.queue = not_sent + held + tuple(chat.queue), []
                if refusal and chat.unsent and not chat.notice:
                    chat.notice = refusal
            elif chat.queue:
                # The window hears this turn end, with its replies, before
                # the waiting message's turn starts (Kelly, #372): one update
                # for both would skip this one's announcement.
                chat.unsent = ()
                finished = self._state(chat)
                chat.unsent_told = chat.unsent
                following = self._begin(chat, chat.queue.pop(0), start=False)
            else:
                chat.unsent = ()
        try:
            if following is not None:
                self._deliver(finished)
                following.start()
            self._notify(chat)
        finally:
            chat.delivering.release()

    def _check_billing(self, chat: _Chat, outcome: str) -> None:
        """What this turn wrote must say GitHub Copilot answered. A completed
        turn must have such a record; any turn with another provider's
        record stops everything."""
        events = self._events(chat.native_id)
        deadline = time.monotonic() + self._billing_wait
        kinds = usage_kinds(events, chat.billing_offset)
        while outcome == "completed" and not kinds and time.monotonic() < deadline:
            time.sleep(0.1)
            kinds = usage_kinds(events, chat.billing_offset)
        if any(kind != "copilot" for kind in kinds):
            self._halt()
        elif outcome == "completed" and not kinds:
            # Not proof of anything wrong (the log may be late), but nothing
            # more is sent in this chat until it's confirmed by reopening.
            with self._lock:
                chat.problem = ("The Chat Place couldn't confirm this answer was billed to "
                                "GitHub Copilot, so this chat won't send until it's opened again.")

    def _halt(self) -> None:
        """Stop every chat: no new turns, running ones cancelled, waiting
        permission requests refused."""
        with self._lock:
            self._halted = ("The Chat Place couldn't confirm an answer came from GitHub "
                            "Copilot, so it has stopped sending to Copilot until it restarts.")
            chats = list(self._chats.values())
            for chat in chats:
                chat.problem = self._halted
        for chat in chats:
            if chat.busy:
                self.stop(chat.native_id, hold=True)
        for chat in chats:
            self._notify(chat)  # every chat shows it, running or not

    def stop(self, native_id: str, *, hold: bool = False) -> Stopped:
        """Cancel the running turn; the messages still waiting come back.
        Waiting permission requests are answered "cancelled" first, as ACP
        asks of a client that cancels. With ``hold`` (a stop the person
        didn't ask for) the messages are kept and given back as unsent when
        the turn ends, rather than returned.

        All of it is one locked step (#758): what the turn's record says,
        what's sent, and what's reported can't come apart, since the turn
        and any other Stop change the record only under the same lock. What
        it sends (the answers, the cancel) is only queued, never waited on,
        so the lock is held only a moment, whichever thread calls this: the
        window's worker, a turn's (_halt), or Copilot's reader (a settings
        change that means Copilot won't ask first)."""
        with self._lock:
            chat = self._chats.get(native_id)
            if chat is None or not chat.busy:
                return Stopped()
            turn = chat.turn
            before = turn.stop
            waiting, chat.queue = tuple(chat.queue), []
            if hold:
                chat.held += waiting
                waiting = ()
            requests = list(chat.requests)
            chat.requests.clear()
            chat.notice = _without_asks(chat.notice)  # nothing waits now
            connection = turn.connection
            if connection is not None and not connection.closed:
                for request_id in requests:
                    try:
                        connection.respond(request_id, {"outcome": {"outcome": "cancelled"}})
                    except copilot_acp.AcpError:
                        pass
            if turn.prompt == PENDING:
                # The turn hasn't decided to send: it sees this and gives its
                # message back unsent. Nothing to cancel, and nothing will be
                # closed, so the window mustn't warn that it will be (#405).
                turn.prompt = HELD_BACK
            if turn.prompt == QUEUED and before != CANCEL_SENT:
                # The prompt is queued, so a cancel queued now reaches
                # Copilot after it (#372). Not once it has returned: the turn
                # is only being checked, and the timer that closes a Copilot
                # ignoring the cancel would end every other chat's turn for
                # nothing (#386). Nor a second time: the first cancel's clock
                # keeps running, so pressing Stop again can't put the forced
                # close off (#405).
                try:
                    turn.stop = self._cancel(chat, turn)
                except Exception:  # noqa: BLE001 - said as a Stop that couldn't ask
                    turn.stop = CANCEL_FAILED
            elif turn.stop == NOT_STOPPED:
                turn.stop = ASKED
            report = _stop_report(turn.prompt, before, turn.stop)
            # An automatic stop (Copilot stopped asking before it acts, or
            # billing couldn't be confirmed) has nobody to press Stop again:
            # if its cancel couldn't be sent, Copilot is closed instead, as
            # for one that ignores a cancel (review of #758).
            close = hold and report == COULDNT_ASK and connection is not None
            if close:
                self._closing(chat, connection,
                              "The Chat Place couldn't ask Copilot to stop, so it closed it. "
                              "Open the chat again to carry on.",
                              "Copilot was closed because another chat couldn't be stopped. "
                              "Open this chat again to carry on.")
            turn_id = str(chat.turns)  # as snapshot() names it
            if not hold and report in STOPPED_A_TURN:
                chat.stopped_turn = turn_id
        if close:
            connection.close()
        self._notify(chat)
        return Stopped(waiting, report, turn_id)

    def _closing(self, chat: _Chat, connection, notice: str, others: str) -> None:
        """With the lock held, before ``connection`` is closed to end
        ``chat``'s turn: say why in it, and in every other chat whose turn
        ends with it."""
        chat.notice = notice
        for other in self._chats.values():
            if other is not chat and other.connection is connection and other.busy:
                other.notice = others

    def _cancel(self, chat: _Chat, turn: _Turn) -> str:
        """Ask Copilot to cancel ``turn``, whose prompt is queued, and start
        the clock that closes Copilot if it doesn't stop in time. With the
        lock held (stop()). CANCEL_SENT, or CANCEL_NOT_SENT if the cancel
        couldn't go out (Copilot is closing, and the turn ends with it),
        which starts no clock. Anything else raised leaves no clock either."""
        connection = turn.connection
        if connection is None or connection.closed:
            return CANCEL_NOT_SENT
        timer = _Timer(self._cancel_grace, self._cancel_overdue, args=(chat, turn))
        timer.daemon = True  # never keeps the app open after it quits
        # Started before the cancel goes, so a clock that can't start sends
        # nothing; it can't act before this locked step has recorded the
        # cancel (_cancel_overdue takes the lock and checks the record).
        timer.start()
        try:
            connection.notify("session/cancel", {"sessionId": chat.native_id})
        except copilot_acp.AcpError:
            timer.cancel()
            return CANCEL_NOT_SENT  # never queued: Copilot is closing
        except BaseException:
            timer.cancel()
            raise
        turn.timer = timer
        return CANCEL_SENT

    def _cancel_overdue(self, chat: _Chat, turn: _Turn) -> None:
        """Copilot didn't stop when asked. Ending the turn here alone would
        leave it free to keep acting, so its process is closed: every turn on
        it ends, and chats are opened again to carry on."""
        with self._lock:
            connection = turn.connection
            overdue = (chat.turn is turn and turn.prompt == QUEUED
                       and turn.stop == CANCEL_SENT and chat.connection is connection)
            if overdue:
                self._closing(chat, connection,
                              "Copilot didn't stop when asked, so The Chat Place closed it. "
                              "Open the chat again to carry on.",
                              "Copilot was closed because another chat didn't stop "
                              "when asked. Open this chat again to carry on.")
        if overdue:
            connection.close()

    def answer(self, native_id: str, request_id, decision: str) -> None:
        """Answer a waiting permission request once. A choice that wasn't
        offered raises ValueError and leaves the request waiting."""
        with self._lock:
            chat = self._chats.get(native_id)
            peek = chat.requests.get(request_id) if chat else None
            cwd = chat.cwd if chat else ""
            places = (chat.locations or (cwd,)) if chat else ()
        # Where a command you allow leaves Copilot's shell (copilot_folder):
        # followed if the strict reading can follow it (cd sub; a command
        # Auto, a rule or this chat allows), otherwise, if it may have moved
        # the shell, commands ask from then on. Worked out first, with no
        # lock held (it reads the disk); location_changed is only ever set,
        # never put back, so two answers at once can't undo each other.
        followed, moves, after = None, False, ()
        if peek is not None and decision == ALLOW_ONCE and peek.method == COMMAND:
            policy = self._policy(chat)
            tracking = copilot_folder.Policy(auto=True, allow=policy.allow, exact=policy.exact)
            followed = copilot_folder.check_command(peek.command, cwd, tracking, places)
            if followed is not None:
                after = followed.locations
            else:
                after = copilot_folder.after_allowed_by_hand(peek.command, cwd, places)
                moves = after is None
        with self._lock:
            chat = self._chats.get(native_id)
            request = chat.requests.get(request_id) if chat else None
            if request is None:
                raise CopilotChatError("That request has already been answered.")
            if self._halted and decision != REJECT:
                raise CopilotChatError(self._halted)
            reply = request.approval_answer(decision)  # raises before anything is removed
            del chat.requests[request_id]
            if not chat.requests:
                # Why it asked is said while it waits; answered, it's gone
                # (Kelly's review of 9064712: "This asks" stayed after).
                chat.notice = _without_asks(chat.notice)
            asked_at = chat.asked_at.pop(request_id, None)
            shared = self._shared(chat)
            if decision == ALLOW_ONCE and request.method == COMMAND:
                # Only a command your rule or a kept command covers, asked
                # after Auto's last edit, ends the ask-once: allowing an
                # unrelated one (Get-Date), which Copilot chooses, doesn't
                # (Kelly's review of 8345ddd).
                if (asked_at == chat.edit_seq and followed is not None
                        and followed.by in (copilot_folder.RULE, copilot_folder.CHAT)):
                    chat.edited = False
                    chat.reopened = False
                chat.started(request.item_id)
                _answered(chat, request.item_id)
                # One you allow to run in the background may change the
                # folder while later requests are checked: commands ask from
                # then on, as after one that may move the shell.
                seen = _preview(chat, request)[1]
                if seen is True:
                    chat.mark_background(request.item_id)
                elif seen is None:
                    chat.location_changed = True  # not described first: not known
            # Before Copilot hears the answer, so nothing after the command
            # can be answered for you first.
            if moves or (after and not _follow(chat, after)):
                chat.location_changed = True
            connection = chat.connection
            folder_changed = shared != self._shared(chat)
        if connection is None or connection.closed:
            raise CopilotChatError("Copilot isn't running.")
        try:
            connection.respond(request_id, reply)
        except copilot_acp.AcpError as exc:
            raise CopilotChatError(str(exc)) from None
        self._notify(chat)
        if folder_changed:
            self._notify_folder(chat)

    # -- what Copilot sends ----------------------------------------------------

    def _chat_on(self, connection, native_id) -> Optional[_Chat]:
        """The chat Copilot means, if it's open on this same connection."""
        with self._lock:
            chat = self._chats.get(native_id)
            return chat if chat is not None and chat.connection is connection else None

    def _on_request(self, connection, request_id, method: str, params: dict) -> None:
        chat = self._chat_on(connection, params.get("sessionId"))
        try:
            request = CopilotRequest.decode(request_id, params, str(chat.turns) if chat else "")
            problem = ""
        except CopilotChatError as exc:
            request, problem = None, str(exc)
        except Exception:  # noqa: BLE001 - a malformed request is declined, not refused
            request, problem = None, UNANSWERABLE
        # Whether Auto, a rule or this chat covers it, worked out first: it
        # reads the disk (links are followed), never with the lock held. The
        # folders it's read from are noted, so a change meanwhile asks.
        # (Worked out even when the shell may have moved or a background
        # program runs, which are checked below, so the chat can say that's
        # why it asks when something would otherwise have answered it.)
        covered, places, why = None, None, ""
        if request is not None and chat is not None:
            with self._lock:
                places = chat.locations
            policy = self._policy(chat)
            copilot_folder.ask_reason()  # forget any earlier check's reason
            try:
                covered = copilot_folder.decide(request, chat.cwd, policy, places or (chat.cwd,))
            except Exception:  # noqa: BLE001 - a check that fails asks, it doesn't decline
                covered = None
            why = copilot_folder.ask_reason()
        with self._lock:
            # Checked and stored in one go, so a Stop can't slip in between
            # and leave this request stored but never answered.
            watched = (chat is not None and not chat.loading and chat.busy and not chat.answered
                       and not chat.stopping and not self._halted)
            if watched and request is not None and len(chat.requests) >= MAX_REQUESTS:
                request, problem = None, "Copilot asked too many things at once; some were declined."
            # A request Auto, a rule or this chat covers is answered here,
            # once, as Allow Once would be, and said; anything else asks.
            # Checked again here, with the lock: a command you allowed by hand
            # meanwhile may have moved the shell; and while one waits for you,
            # it may yet, before Copilot runs this one (the third review).
            command_waiting = any(r.method == COMMAND for r in chat.requests.values()) \
                if chat is not None else False
            # This folder and those inside or holding it (_related): a
            # program allowed in any of them may run what Auto changes here.
            related = self._related(chat) if chat is not None else []
            running_here = any(folder.live() for folder in related)
            # A command allowed here runs in the background: commands ask
            # until its end is seen (_Folder.background).
            background_here = any(folder.live_background() for folder in related)
            ask_once = chat is not None and (chat.edited or chat.reopened)
            shared = self._shared(chat) if chat is not None else None
            # Only in agent mode: plan mode promises not to edit your files,
            # and nothing is answered for it (Claude's review of #426).
            auto = (watched and covered is not None and request is not None and chat.safe
                    and chat.mode == AGENT_MODE
                    and ALLOW_ONCE in request.offered() and request.reviewable()
                    # Still on: Auto turned off, or a kept command removed,
                    # while this was worked out mustn't answer it (Claude's
                    # review of Auto).
                    and (covered.by != copilot_folder.AUTO or chat.auto)
                    and (covered.by != copilot_folder.CHAT
                         or request.command.strip() in self._allowed_here.get(chat.native_id, ()))
                    # A command only as Copilot previewed it, in the
                    # foreground (_remember_preview).
                    and (request.method != COMMAND or _preview(chat, request)[1] is False)
                    # Auto's file changes ask while a program allowed in
                    # this chat may still be running.
                    and not (request.method == FILES and running_here)
                    # After Auto changed a file, your rules and kept commands
                    # ask until you allow a command yourself.
                    and not (ask_once and covered.by in (copilot_folder.RULE,
                                                         copilot_folder.CHAT))
                    and not (request.method == COMMAND
                             and (chat.location_changed or command_waiting or background_here
                                  or chat.locations != places
                                  or not _follow(chat, covered.locations))))
            if auto:
                if request.method == FILES:
                    for folder in related:
                        folder.edited = True
                        folder.edit_seq += 1
                else:
                    _answered(chat, request.item_id)
                    if covered.by != copilot_folder.AUTO:
                        chat.started(request.item_id)
                chat.auto_count += 1
                # The whole command, not its first line: all of it ran.
                what = (f"Command: {' '.join(request.command.split())}"
                        if request.method == COMMAND else request.summary())
                said = f"{what}{_BY.get(covered.by, '')}"
                # Kept for the list Chat Permissions shows (#426); the
                # command check refuses anything longer than it keeps.
                chat.auto_allowed = (chat.auto_allowed + [(chat.auto_count, said[:500])])[-200:]
            elif watched and request is not None:
                chat.requests[request_id] = request
                chat.asked_at[request_id] = chat.edit_seq
                text = _ask_reason(chat, request, covered, why, running=running_here,
                                   background=background_here, another_waiting=command_waiting,
                                   ask_once=ask_once)
                if text and text not in chat.notice:
                    chat.notice = f"{chat.notice} {text}" if chat.notice else text
            elif watched:
                chat.notice = problem
            folder_changed = chat is not None and shared != self._shared(chat)
        if auto:
            try:
                connection.respond(request_id, request.approval_answer(ALLOW_ONCE))
            except copilot_acp.AcpError:
                pass  # Copilot is closing; the turn ends with it
        elif not watched or request is None:
            # Not a running turn of ours, or not answerable safely: never
            # allow something nobody is watching.
            try:
                connection.respond(request_id, {"outcome": {"outcome": "cancelled"}})
            except copilot_acp.AcpError:
                pass  # Copilot is closing; the turn ends with it
            if not watched:
                return
        self._notify(chat)
        if folder_changed:
            self._notify_folder(chat)

    def _on_notification(self, connection, method: str, params: dict) -> None:
        if method != "session/update":
            return
        update = params.get("update") if isinstance(params.get("update"), dict) else {}
        chat = self._chat_on(connection, params.get("sessionId"))
        if chat is None:
            return
        folder_changed = False
        with self._lock:
            kind = update.get("sessionUpdate")
            # Settings changes count even while history is replayed.
            if kind in ("config_option_update", "current_mode_update"):
                if kind == "config_option_update":
                    chat.apply(_settings(update.get("configOptions")))
                    chat.apply_models(update.get("configOptions"))
                    self._seen_models(chat)
                else:
                    chat.mode = _text(update.get("currentModeId"), 500)
                unsafe_turn = chat.busy and not chat.safe and not chat.stopping
                if unsafe_turn:
                    chat.notice = ("Copilot stopped asking before it acts, so The Chat Place "
                                   "stopped this turn.")
            elif chat.loading:
                return  # history replayed by session/load is history
            elif kind == "agent_message_chunk":
                content = update.get("content") if isinstance(update.get("content"), dict) else {}
                piece = _text(content.get("text"))
                if not piece:
                    return
                if not chat.reply_open:
                    chat.replies.append([f"{chat.turns}:{len(chat.replies)}", []])
                    chat.reply_open = True
                chat.replies[-1][1].append(piece)
                now = time.monotonic()
                if now - chat.last_chunk_notice < CHUNK_NOTIFY_SECONDS:
                    return  # the turn's end, or the next update, shows it
                chat.last_chunk_notice = now
            elif kind in ("tool_call", "tool_call_update"):
                chat.reply_open = False  # text after a tool is a new reply
                _count_for_sounds(chat, kind, update)
                shared = self._shared(chat)
                _remember_preview(chat, update)
                folder_changed = shared != self._shared(chat)
                if _text(update.get("title"), 500):
                    chat.activity = _text(update.get("title"), 500)
            elif kind == "usage_update":
                used, size = update.get("used"), update.get("size")
                if isinstance(used, int) and isinstance(size, int):
                    before, after = chat.context, (used, size)
                    if (before[1] > 0 and after[1] > 0
                            and before[0] / before[1] >= CONTEXT_WARNING > after[0] / after[1]):
                        # Compacted from past the window's 80% warning to below
                        # it: the warning can be said again (Kelly, #372).
                        chat.context_epoch += 1
                    chat.context = (used, size)
            else:
                return
        if kind in ("config_option_update", "current_mode_update") and unsafe_turn:
            self.stop(chat.native_id, hold=True)
        self._notify(chat)
        if folder_changed:
            self._notify_folder(chat)

    # -- state -----------------------------------------------------------------

    def known(self) -> list:
        """(native id, folder) of each chat open in this runtime, so a new
        chat can be listed before Copilot has written its log."""
        with self._lock:
            return [(chat.native_id, chat.cwd) for chat in self._chats.values()]

    def snapshot(self, native_id: str) -> Optional[CopilotChatState]:
        with self._lock:
            chat = self._chats.get(native_id)
            return None if chat is None else self._state(chat)

    def _state(self, chat: _Chat) -> CopilotChatState:
        if chat.problem:
            state = STATUS_UNAVAILABLE
        elif chat.requests:
            state = NEEDS_YOU
        elif chat.busy:
            state = WORKING
        else:
            state = IDLE
        return CopilotChatState(
            native_id=chat.native_id, state=state, turn_id=str(chat.turns), outcome=chat.outcome,
            replies=tuple((rid, "".join(pieces)) for rid, pieces in chat.replies),
            requests=tuple(chat.requests.values()), queued=tuple(chat.queue), unsent=chat.unsent,
            problem=chat.problem, started_at=chat.started_at, activity=chat.activity,
            notice=chat.notice, context_used=chat.context[0], context_size=chat.context[1],
            context_epoch=chat.context_epoch, checking=chat.busy and chat.answered,
            mode=chat.mode, auto=chat.auto, auto_allowed=tuple(chat.auto_allowed),
            rules_broken=chat.rules_broken,
            location_changed=chat.location_changed, answering=chat.answering or chat.auto,
            running=any(folder.live() for folder in self._related(chat)),
            background=any(folder.live_background() for folder in self._related(chat)),
            stopped_turn=chat.stopped_turn,
            changed_paths=chat.changed_paths, model=chat.model, models=chat.models,
            tools_started=chat.tools_started, edits_made=chat.edits_made,
            token_usage=(ContextReport(min(1.0, chat.context[0] / chat.context[1]), chat.context[1])
                         if chat.context[1] > 0 and chat.context[0] >= 0 else None))

    def _shared(self, chat: _Chat) -> tuple:
        """What this chat's state says of its folder and those related to it,
        which other chats there say too (with _lock held)."""
        related = self._related(chat)
        return (any(folder.live() for folder in related),
                any(folder.live_background() for folder in related))

    def _notify_folder(self, chat: _Chat) -> None:
        """Tell the other chats sharing this one's folder when what they share
        changed, or their status goes stale (Kelly's review of 5d378b4)."""
        with self._lock:
            related = self._related(chat)
            others = [other for other in self._chats.values()
                      if other is not chat and any(other.folder is folder for folder in related)]
        for other in others:
            self._notify(other)

    def _notify(self, chat: _Chat) -> None:
        ended = False
        with chat.delivering:
            with self._lock:
                if chat.auto and chat.mode and chat.mode != AGENT_MODE and not chat.loading:
                    # Copilot (or a switch, or reopening) left agent mode:
                    # Auto ends with it, and the chat says so.
                    chat.auto, ended = False, True
                    chat.notice = (f"{chat.notice} " if chat.notice else "") + AUTO_ENDED
                state = self._state(chat)
                # The window puts unsent messages back in the message box
                # when an update has them, so each is in one update only (as
                # Codex's); snapshot() still shows them.
                if chat.unsent and chat.unsent_told is chat.unsent:
                    state = replace(state, unsent=())
                chat.unsent_told = chat.unsent
            self._deliver(state)
        if ended and self._auto_ended is not None:
            try:
                self._auto_ended(chat.native_id)
            except Exception:  # noqa: BLE001 - the choice kept is put back next time it's made
                pass

    def _deliver(self, state: CopilotChatState) -> None:
        try:
            self._on_update(state)
        except Exception:  # noqa: BLE001 - the window's problem mustn't stop the turn
            pass
