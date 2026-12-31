"""What gets said when a session replies or finishes a turn.

Pure text decisions, separate from speaking them, so they can be tested.
The level comes from the speech settings: full, summary or silent.
"""
from __future__ import annotations

import re
from typing import Optional

from .speech import (ANNOUNCE_FULL, ANNOUNCE_SILENT, ANNOUNCE_SUMMARY, CODE_NOTE,
                     strip_for_speech, without_code_blocks)
from .sessions import NEEDS_YOU, STATUS_UNAVAILABLE, end_sentence, state_with_detail
from .ui_text import cut_line, headings_as_sentences


#: Words a full stop follows without ending the sentence ("e.g. the docs").
_ABBREVIATIONS = {"e.g", "i.e", "etc", "vs", "cf", "dr", "mr", "mrs", "ms", "st", "jr",
                  "sr", "no", "fig", "approx", "dept", "inc", "ltd", "co"}
_SENTENCE_END = re.compile(r"[.?!](?= )")


def _ends_sentence(text: str, index: int) -> bool:
    """Whether the mark at ``index`` (followed by a space) ends a sentence."""
    following = text[index + 2:index + 3]
    if following.islower():
        return False
    if text[index] != ".":
        return True
    word = text[:index].rsplit(" ", 1)[-1].lower()
    # A lone letter is an initial ("J. Smith") or the end of "e.g.".
    return len(word) > 1 and word not in _ABBREVIATIONS


def _cut_at_word(text: str, limit: int) -> str:
    """At most ``limit`` characters, on a word boundary unless one word
    (a URL, say) fills it, without trailing punctuation."""
    head = text[:limit]
    cut = (head.rsplit(" ", 1)[0] if " " in head else head).rstrip(" ,;:.")
    return cut or head


#: A heading on the first line with anything in it (#744).
_LEADING_HEADING = re.compile(r"\A(?:[ \t]*\r?\n)*[ \t]{0,3}#{1,6}[ \t]+[^\n]*(?:\n|\Z)")


def _words(text: str) -> str:
    """A reply as it's spoken whole: each heading a sentence of its own,
    without its #s, so it doesn't run into the text after it (#744)."""
    return headings_as_sentences(text or "").strip()


def first_sentence(text: str, limit: int = 200) -> str:
    """The first sentence of ``text`` on one line, at most ``limit``
    characters. A heading at the start is a sentence of its own, without
    its #s, and the first sentence after it follows, if there's room:
    "What changed. The upload test failed one run in ten." (#744); the
    heading alone says little."""
    match = _LEADING_HEADING.match(text or "")
    if match:
        head = " ".join(headings_as_sentences(match.group().lstrip("\r\n")).split())
        rest = text[match.end():]
        if not head:
            return first_sentence(rest, limit)
        if len(head) > limit:
            return _cut_at_word(head, limit) + "…"
        room = limit - len(head) - 1
        body = first_sentence(rest, room) if rest.strip() and room >= 40 else ""
        return f"{head} {body}" if body else head
    stripped = " ".join(headings_as_sentences(text or "").split())
    for match in _SENTENCE_END.finditer(stripped, 0, limit):
        if match.start() > 0 and _ends_sentence(stripped, match.start()):
            return stripped[: match.start() + 1]
    if len(stripped) <= limit:
        return stripped
    return _cut_at_word(stripped, limit) + "…"


def cost_phrase(cost: str) -> str:
    """An API-credit cost as a phrase (#663): "6 cents", "cost not known",
    or "at no cost" for nothing ("Answer, nothing" reads as no answer)."""
    return "at no cost" if cost == "nothing" else cost


def cost_after(cost: str) -> str:
    """What goes after "Paid replied" for an API-credit cost (#663): ", 6
    cents", ", cost not known", " at no cost" for nothing ("replied,
    nothing" reads as no reply), or "" for none to say."""
    if not cost:
        return ""
    return " at no cost" if cost == "nothing" else f", {cost}"


def then(text: str, more: str) -> str:
    """``more`` said after ``text`` as a sentence of its own: a full stop
    first if ``text`` doesn't end one (a reply ending in a code block, say),
    so the two don't run together (#749)."""
    text = (text or "").rstrip()
    if not more:
        return text
    if not text:
        return more
    end = "" if text.endswith((".", "!", "?", "…", ":")) else "."
    return f"{text}{end} {more}"


def reply_text(title: str, reply: str, level: str, cost: str = "",
               woke: bool = False, remote: bool = False) -> Optional[str]:
    """A session's reply. None means say nothing. ``cost``: what a reply on
    API credits cost, in words ("6 cents", billing.cost_words), said before
    the reply so a long one doesn't hide it (#658). ``woke``: the answer to a
    check Claude set for later, in a turn it started by itself (#749):
    "PR 749, scheduled check: The checks passed." ``remote``: the answer to a
    message sent over Remote Control, from claude.ai or the Claude app
    (#118): "PR 749 replied over Remote Control. Done." """
    if level == ANNOUNCE_SILENT or not (reply or "").strip():
        return None
    # Without its markdown marks (#859): speech drops them anyway, and the
    # status bar shows this text, "You sent 2 lines", not "**2 lines**". A
    # reply over Remote Control and a scheduled check's answer are in the
    # same words as any other reply (#870's review).
    if remote:
        return _head_and_reply(f"{title} {REPLIED_REMOTE}{cost_after(cost)}", reply, level)
    if woke:
        return _head_and_reply(f"{title}, {SCHEDULED_CHECK}{cost_after(cost)}", reply, level,
                               whole=": ")
    return _head_and_reply(f"{title} replied{cost_after(cost)}", reply, level)


def _head_and_reply(head: str, reply: str, level: str, whole: str = ". ") -> str:
    """``head`` and then a reply, as its announcement level has it: whole
    (``reply_words``, after ``whole``), or its first sentence and how many
    words it has. A reply with nothing to say once its marks are gone (a
    rule, "---") is the head alone: "Answer.", never "Answer:  1 words."."""
    if level == ANNOUNCE_SUMMARY:
        sentence = reply_sentence(reply)
        if not sentence:
            return f"{head}."
        count = len(_words(reply).split())
        return f"{head}: {sentence} {count} {'word' if count == 1 else 'words'}."
    words = reply_words(reply)
    return f"{head}{whole}{words}" if words else f"{head}."


def progress_text(text: str, level: str) -> Optional[str]:
    """What an AI wrote as it works in the open chat, as it comes (#1013):
    at Full, whole. At Summary you hear only the answer, so None, as at
    Silent; it's on the status bar."""
    return reply_words(text) or None if level == ANNOUNCE_FULL else None


def reply_words(reply: str) -> str:
    """A reply whole, in the words the messages list reads it in
    (``spoken_markdown``): no marks, a list item's "-" gone and its line a
    sentence, a code block said as what it is. 0.6.7 bld01's acceptance test
    read the status bar's "- First point: …", which the list doesn't say."""
    return _described(reply, True) or strip_for_speech(_words(reply))


def reply_sentence(reply: str, limit: int = 200) -> str:
    """A reply's first sentence (``first_sentence``) in the same words as
    ``reply_words``: no marks, and no list item's "-" ("Summary. First point:
    …", not "Summary. - First point: …")."""
    text = without_code_blocks(reply or "", f"\n{CODE_NOTE}\n")
    text = "\n".join(_LIST_MARKER.sub("", line) for line in text.split("\n"))
    return strip_for_speech(first_sentence(text, limit))


#: Before the answer to a check Claude set for later (#749).
SCHEDULED_CHECK = "scheduled check"

#: After a chat's title, for the answer to a message sent to it over Remote
#: Control (#118).
REPLIED_REMOTE = "replied over Remote Control"


def aside_text(answer: str, level: str) -> Optional[str]:
    """Ask Aside's answer (#468), said as it arrives: the answer to a key
    press. None means say nothing. In the words a reply is announced in
    (``reply_words``, ``reply_sentence``): spoken as written, it kept its
    list dashes and line breaks, and a code block was "Code block omitted"
    where the reply announcement of the same text says what it is (0.6.7
    bld04's acceptance test, #870)."""
    if level == ANNOUNCE_SILENT or not (answer or "").strip():
        return None
    return _head_and_reply("Answer", answer, level)


def peer_text(title: str, sender: str, message: str, level: str) -> Optional[str]:
    """Another Claude session sent the open session a message (#123): a reply
    from a session on another computer, say. None means say nothing."""
    if level == ANNOUNCE_SILENT or not (message or "").strip():
        return None
    who = sender or "another session"
    if level == ANNOUNCE_SUMMARY:
        return f"{title}: message from {who}: {first_sentence(message)}"
    return f"{title}: message from {who}. {_words(message)}"


def turn_end_text(title: str, state: str, detail: str, reply: str, level: str) -> Optional[str]:
    """A session finished a turn (used for sessions The Chat Place only watches)."""
    if level == ANNOUNCE_SILENT or state == STATUS_UNAVAILABLE:
        return None
    head = f"{title} finished"
    if state == NEEDS_YOU:
        head = state_with_detail(f"{title} needs you", detail)
    head = end_sentence(head)
    if not (reply or "").strip():
        return head
    if level == ANNOUNCE_SUMMARY:
        return f"{head} {first_sentence(reply)}"
    return f"{head} {_words(reply)}"


#: The most of Kelly's own message read back at the full level. It's an echo
#: of what he just typed, not news: a pasted log shouldn't talk for minutes.
OWN_LIMIT = 300

# Up to two digits: "1. first" is a list item, "2026. That year" is not.
# A task-list box goes with the marker; a marker alone on a line counts too.
_LIST_MARKER = re.compile(r"^\s*(?:[-*+]|\d{1,2}[.)])(?:\s+\[[ xX]\])?(?:\s+|$)")
_HEADING_LINE = re.compile(r"^\s*#{1,6}\s")
_ONLY_MARKS = re.compile(r"[\s\-*_.,;:]*")


def _end_sentence(text: str) -> str:
    text = text.rstrip(" ,;:")
    return text if text[-1:] in (".", "?", "!", "…") else text + "."


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'s' if count != 1 else ''}"


def counted(count: int, word: str) -> str:
    """A count and what it counts, agreeing in number: "1 session", "0
    sessions", "12 sessions"."""
    return _plural(count, word)


def session_counts(total: int, need_you: int, working: int) -> str:
    """The session list's totals, said at start-up and on F5: "12 sessions:
    1 needs you, 3 working." Each count agrees in number: "1 session: 0
    need you, 0 working." """
    return f"{counted(total, 'session')}: {state_counts(need_you, working)}"


def state_counts(need_you: int, working: int) -> str:
    """How many need you and how many are working: "1 needs you, 3
    working." On F5 with a filter on, it follows the filter's line and
    counts only the chats the list shows (#908)."""
    return f"{need_you} need{'s' if need_you == 1 else ''} you, {working} working."


def _own_words(message: str, level: str, read_back: bool) -> Optional[str]:
    """The part of Kelly's own message to read back. None means don't.

    Lines are sorted out before markdown is stripped, while a heading still
    has its ``#``: a heading, a list item, a code block or a blank line
    ends a sentence; other line breaks are wrapped prose and read on. Then
    the summary level takes the first sentence and the full level caps the
    length, counting what's left in words and code blocks.
    """
    if not read_back or level == ANNOUNCE_SILENT:
        return None
    flat = spoken_markdown(message)
    if not flat:
        return None
    if level == ANNOUNCE_SUMMARY:
        return _end_sentence(first_sentence(flat))
    # The limit counts the words, not the full stop added after them.
    if len(flat.rstrip(".")) <= OWN_LIMIT:
        return flat
    cut = _cut_at_word(flat, OWN_LIMIT)
    rest = flat[len(cut):]
    blocks = rest.count(CODE_NOTE)
    words = len(rest.replace(CODE_NOTE, " ").split())
    if " " not in flat[:OWN_LIMIT]:
        words = max(words - 1, 0)  # the long word was cut, not left out
    more = [_plural(words, "more word")] if words else []
    if blocks:
        more.append("a code block" if blocks == 1 else _plural(blocks, "code block"))
    return f"{cut}… and {' and '.join(more)}." if more else f"{cut}…"


def spoken_markdown(message: str, describe_code: bool = False) -> str:
    """A message's markdown as words to be spoken, whole: headings, list
    items, code blocks and blank lines end sentences, wrapped lines read on,
    markdown marks are dropped, and a code block is "Code block omitted", or
    with ``describe_code`` says what it is ("Code block, Python, 14 lines.",
    #17). "" if nothing is left. Used for read-back and for reading a whole
    message in the messages list (#11)."""
    return _described(message, describe_code)


def lines_in_words(text: str) -> str:
    """Markdown with no code blocks in it, line for line, in the words
    ``spoken_markdown`` uses: marks and a list item's "-" dropped, a heading
    a sentence, a line of only marks (a rule) gone. Unlike it, the lines stay
    lines and nothing is added at their ends, for a box read by line (Ask
    Aside's Answer box). Each line is taken alone, so bold or italic that
    runs onto the next line keeps its stars: rare in a reply, and the words
    are all still there."""
    shown: list = []
    for raw in headings_as_sentences(text or "").split("\n"):
        line = " ".join(strip_for_speech(_LIST_MARKER.sub("", raw)).split())
        if not raw.strip():
            if shown and shown[-1]:
                shown.append("")  # one blank line between paragraphs
        elif not _ONLY_MARKS.fullmatch(line):
            shown.append(line)
    return "\n".join(shown).strip("\n")


def _described(message: str, describe_code: bool) -> str:
    """``spoken_markdown``'s work. ``reply_words`` asks it directly: one
    reply, worked out where it's announced, not a chat's rows, which are
    worked out where the chat is read, off the window's thread (#799, whose
    tests watch ``spoken_markdown`` for that)."""
    flat = _spoken_markdown(message)
    if describe_code and CODE_NOTE in flat:
        from .codeblocks import find_code_blocks
        blocks = find_code_blocks(message)
        # Only when both ways of finding blocks agree; otherwise the plain note.
        if len(blocks) == flat.count(CODE_NOTE):
            for block in blocks:
                flat = flat.replace(CODE_NOTE, block.describe() + "\uE000", 1)
            flat = flat.replace("\uE000", ".")
    return flat


def first_spoken_line(message: str, limit: int = 300) -> str:
    """The first line of ``message`` with anything to say, without its markdown
    marks and otherwise as it's written: a web address is whole, a heading ends
    as a sentence and a code block is what it is, as in ``spoken_markdown``.
    "" if nothing is left (#799)."""
    lines = _spoken_lines(message, first_only=True)
    if not lines:
        return ""
    spoken, _ends, heading = lines[0]
    if spoken == CODE_NOTE:
        from .codeblocks import find_code_blocks
        blocks = find_code_blocks(message)
        return f"{blocks[0].describe()}." if blocks else spoken
    if heading and not spoken.endswith((".", "?", "!", ":", "…")):
        spoken += "."
    return cut_line(spoken, limit)


def _spoken_markdown(message: str) -> str:
    lines = _spoken_lines(message)
    if not lines:
        return ""
    parts = [_end_sentence(spoken) if ends or i == len(lines) - 1 else spoken
             for i, (spoken, ends, _heading) in enumerate(lines)]
    # Once more over the joined text: emphasis can span a line break.
    return " ".join(strip_for_speech(" ".join(parts)).split())


def _spoken_lines(message: str, first_only: bool = False) -> list:
    """Each line with anything to say: (its words, whether a sentence must end
    after it, whether it's a heading)."""
    text = without_code_blocks(message or "", f"\n{CODE_NOTE}\n")
    lines = []
    quoting = False
    for raw in text.splitlines():
        structural = bool(_HEADING_LINE.match(raw) or _LIST_MARKER.match(raw)
                          or raw.strip() == CODE_NOTE)
        quote = raw.lstrip().startswith(">")
        spoken = " ".join(strip_for_speech(_LIST_MARKER.sub("", raw)).split())
        if _ONLY_MARKS.fullmatch(spoken):
            if lines:  # a blank or marker-only line ends the line before it
                lines[-1] = (lines[-1][0], True, lines[-1][2])
            continue
        # Moving into or out of a quote ends a sentence too.
        if lines and (structural or quote != quoting):
            lines[-1] = (lines[-1][0], True, lines[-1][2])
        quoting = quote
        lines.append((spoken, structural, bool(_HEADING_LINE.match(raw))))
        if first_only:
            break
    return lines


def api_sent_text(title: str) -> str:
    """A message went into a chat on API credits (#663): said alone (a
    steer, Send Now, a queued message going on its own, an aside), and as
    what's said again if an interruption may have cut it off. It names the
    chat, so two chats' are never taken for one."""
    return f"Sent on API credits to {title}."


def untaken_text(title: str, kinds, sure: bool = True) -> str:
    """Steered or Send Now messages that went back to the message box at a
    turn's end, Stop most of all, because Claude didn't take them in (#238,
    #663). ``kinds``: each one's ("steer" or "now"). ``sure`` False: Claude
    Code doesn't say what it took in, so they may have gone in."""
    kinds = list(kinds)
    if len(kinds) == 1:
        what = "Your steered message" if kinds[0] == "steer" else "Your Send Now message"
        verb, back = "wasn't", "It's"
    else:
        what, verb, back = f"Your {len(kinds)} messages", "weren't", "They're"
    taken = f"{verb} taken in" if sure else "may not have been taken in"
    return f"{what} for {title} {taken}. {back} back in the message box."


#: The status bar's word, not spoken, from Enter in an API chat until the
#: message has really gone and its read-back is said (#663).
API_SENDING = "Sending on API credits…"


def sent_text(title: str, message: str, level: str, read_back: bool,
              queued: bool = False, api: bool = False) -> str:
    """Confirmation that Kelly's message went to Claude. Which session comes
    first, so it's heard even if the read-back is cut short. A queued
    message was read back when it was queued, so it isn't read again.
    ``api``: the chat is on API credits, and this is said once the message
    really went (#663), so it says that too: "Sent on API credits to
    Budget: …"."""
    if queued:
        return (api_sent_text(title) if api
                else f"Sent your queued message. {title} is working.")
    words = _own_words(message, level, read_back)
    if words is None:
        return api_sent_text(title) if api else f"Sent. {title} is working."
    return f"Sent on API credits to {title}: {words}" if api else f"Sent to {title}: {words}"


def queued_text(title: str, message: str, level: str, read_back: bool,
                added: bool = False) -> str:
    """Confirmation that Kelly's message waits for the running turn."""
    words = _own_words(message, level, read_back)
    if words is None:
        head = "Also queued" if added else "Queued"
        return f"{head}. It will be sent when {title} finishes."
    head = "Also queued for" if added else "Queued for"
    return f"{head} {title}: {words}"


def steered_text(title: str, message: str, level: str, read_back: bool,
                 accepted: bool = False) -> str:
    """Confirmation that Kelly's message went into the running turn without
    stopping it (#238, #239). ``accepted``: the provider has said it has it
    (Codex); otherwise it's on its way, taken in at the next step (Claude)."""
    words = _own_words(message, level, read_back)
    if words is None:
        return (f"Steered {title}. It has your message." if accepted
                else f"Steering {title}. It takes your message at its next step.")
    return f"{'Steered' if accepted else 'Steering'} {title}: {words}"


def stopped_text(title: str) -> str:
    """A turn you stopped has ended (#915), for Claude, Codex and Copilot
    alike: it isn't a failure, so it doesn't say one. "Stopping." was said
    as you pressed Stop."""
    return f"{title}: stopped."


def steer_taken_text(title: str, late: bool) -> str:
    """Claude took a steered message in: into the work, or (``late``) after
    it had already answered, so it's answering it now."""
    if late:
        return f"{title} had finished, and is answering your message now."
    return f"{title} has your message."


#: Said once a run when suggestions are on but Claude Code isn't offering
#: them to this account (#709).
SUGGESTIONS_NOT_OFFERED = ("No suggestion: Claude Code isn't offering suggestions to your "
                           "account yet.")

#: Said when a suggestion is put in your message box and no sound tells you:
#: the Prompt suggested event's own words, never the suggestion (#474).
PROMPT_SUGGESTED = "Prompt suggested."


def background_text(tasks) -> str:
    """What a session left running when it answered (#161): the turn stays
    open for it, and Claude carries on when it finishes."""
    names = [" ".join(str(t).split()) for t in tasks if str(t).strip()]
    if not names:
        return "Still running in the background."
    return "Still running in the background: " + "; ".join(names) + "."


def status_text(text: str, limit: int = 150) -> str:
    """The same news, short enough for the status bar: cut at a word, with
    "…" (``cut_line``). Cut mid-word, "a slow server" was "a slow se…"
    (0.6.7 bld01's acceptance test). Nothing else in it is changed."""
    flat = " ".join((text or "").split())
    return flat if len(flat) <= limit else cut_line(flat, limit - 1)


__all__ = ["first_sentence", "reply_text", "turn_end_text", "status_text",
           "sent_text", "queued_text", "activity_text", "background_text",
           "ANNOUNCE_FULL", "ANNOUNCE_SUMMARY", "ANNOUNCE_SILENT"]


#: Tool calls in a row, each this many characters at most when read one by one.
ACTIVITY_DETAIL_LIMIT = 120
#: How many tool calls in a row are read one by one before they're counted.
ACTIVITY_LIST_MAX = 3


def activity_text(items, level: str) -> Optional[str]:
    """What to say for a burst of activity in the open session (#12), with
    Show Tool Activity on. ``items`` are ("tool", "Bash: git status") and
    ("text", "Let me check the build.") pairs, oldest first; text is what
    Claude wrote between tool calls.

    Full: up to three tool calls in a row are read with what they act on
    ("Using Bash: git status; Read: main.py."); more are counted ("Using Read
    4 times, then Bash."), so speech never falls far behind. Text is read
    as written, up to about a sentence or two. Summary: tools are always
    counted, text is its first sentence. Silent: nothing (the status bar
    still shows it). None if there's nothing to say.
    """
    if level == ANNOUNCE_SILENT or not items:
        return None
    parts = []
    run = []

    def end_run():
        if not run:
            return
        if level == ANNOUNCE_FULL and len(run) <= ACTIVITY_LIST_MAX:
            def short(detail):
                name, sep, rest = detail.partition(":")
                detail = " ".join((tool_name_spoken(name) + sep + rest).split())
                return detail if len(detail) <= ACTIVITY_DETAIL_LIMIT \
                    else _cut_at_word(detail, ACTIVITY_DETAIL_LIMIT) + "…"
            listed = "; ".join(short(d) for d in run)
            parts.append(_end_sentence(f"Using {listed}"))
        else:
            names = []  # (name, count), consecutive repeats merged
            for detail in run:
                name = tool_name_spoken(detail.split(":", 1)[0])
                if names and names[-1][0] == name:
                    names[-1] = (name, names[-1][1] + 1)
                else:
                    names.append((name, 1))
            if len(names) > ACTIVITY_LIST_MAX:
                # Back and forth (Read, Bash, Read, Bash): count each tool once.
                totals = {}
                for name, count in names:
                    totals[name] = totals.get(name, 0) + count
                said = [_times(n, c) for n, c in totals.items()]
                parts.append(_end_sentence("Using " + _and_list(said)))
            else:
                said = [_times(n, c) for n, c in names]
                parts.append(_end_sentence("Using " + ", then ".join(said)))
        run.clear()

    for kind, text in items:
        if kind == "tool":
            run.append(text or "a tool")
            continue
        end_run()
        words = " ".join(strip_for_speech(without_code_blocks(text or "", f" {CODE_NOTE} "))
                         .split())
        if not words:
            continue
        if level == ANNOUNCE_SUMMARY:
            parts.append(_end_sentence(first_sentence(words)))
        elif len(words) <= OWN_LIMIT:
            parts.append(_end_sentence(words))
        else:
            parts.append(_cut_at_word(words, OWN_LIMIT) + "…")
    end_run()
    return " ".join(parts) or None


def tool_name_spoken(name: str) -> str:
    """A tool's name as it reads aloud: an MCP tool's "mcp__github__create_issue"
    is "github create issue"."""
    name = (name or "").strip() or "a tool"
    if name.startswith("mcp__"):
        name = " ".join(part.replace("_", " ") for part in name[5:].split("__") if part)
    return name or "a tool"


def _times(name: str, count: int) -> str:
    if count == 1:
        return name
    return f"{name} twice" if count == 2 else f"{name} {count} times"


def _and_list(items) -> str:
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]
