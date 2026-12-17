"""Console output pasted into a message, made a code block (#701).

Text copied from a console window arrives unmarked, every line padded with
spaces to the window's width, so it read as one long paragraph, unlike the
rest of the chat, whichever AI wrote it. Pasted into a message box, it goes
in trimmed and fenced as a "console" code block instead, in view before it's
sent, so it can be changed or taken out of the block.

Only clear console output counts: a shell prompt, PowerShell's or Python's
error lines, or several lines padded with spaces. Text already holding a
fence, or a single line, is left as it is.
"""
from __future__ import annotations

import re

#: The language a pasted block is given: "Code block, Console, 12 lines".
LANGUAGE = "console"

#: A prompt, and only a prompt: each starts with the place it's in, a path
#: (or a PowerShell drive such as HKLM:\), never words, so prose that happens
#: to start with "PS", a path or an email address isn't taken for one. A
#: Command Prompt's ">" ends the path, and what's typed after it is a
#: command, never a number ("size>2GB").
_PROMPT = re.compile(
    r"^(?:PS (?:[A-Za-z]:\\|[A-Za-z]{2,}:\\|/|~|\\\\)[^\n<>|\"]{0,260}>"  # PowerShell: PS C:\dev>
    r"|[A-Za-z]:\\[^\n<>|\"*?]{0,260}(?<![ -])>(?!\d)"  # Command Prompt: C:\dev>, not "x -> y"
    r"|[\w.-]+@[\w.-]+:[^\s$#]*[$#](?: |$)"       # bash: me@host:~/dev$
    r"|[\w.-]+@[\w.-]+ [^\s%]+ %(?: |$))")        # zsh on a Mac: me@host dev %
_ERROR = re.compile(
    r"^(?:\s*\+ ~{3,}\s*$"              # PowerShell's underline
    r"|\s*\+ (?:CategoryInfo|FullyQualifiedErrorId)\s*:"
    r"|At line:\d+ char:\d+"
    r"|Traceback \(most recent call last\):)")
#: A Markdown fence: indented at most three spaces (in a quote or not), as
#: CommonMark has it. Python 3.11+ underlines failing code with ~ and ^
#: ("    ~~~~~^^^^"), indented further and never a fence.
_FENCE = re.compile(r"^ {0,3}(?:> ?)*(`{3,}|~{3,}(?![^\n]*\^))")


def inside_fence(text: str) -> bool:
    """Whether the end of ``text`` is inside a code block it opened and
    didn't close: a fence pasted there would close that block early."""
    open_fence = ""
    for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        match = _FENCE.match(line)
        if not match:
            continue
        fence = match.group(1)
        if not open_fence:
            open_fence = fence
        elif (fence[0] == open_fence[0] and len(fence) >= len(open_fence)
              and not line.strip().lstrip("> ")[len(fence):].strip()):
            open_fence = ""  # a closing fence has nothing after it
    return bool(open_fence)
#: A console pads each line to the window's width: this many spaces at least.
_PADDING = re.compile(r"\S {20,}$")


def is_console(text: str) -> bool:
    """Whether pasted ``text`` is console output to put in a code block."""
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    filled = [line for line in lines if line.strip()]
    if len(filled) < 2 or any(_FENCE.match(line) for line in lines):
        return False
    if any(_PROMPT.match(line) or _ERROR.match(line) for line in filled):
        return True
    padded = sum(1 for line in filled if _PADDING.search(line))
    return padded >= 3 and padded * 2 >= len(filled)


def as_code_block(text: str) -> str:
    """``text`` with each line's trailing spaces and the blank lines around
    it gone, fenced as a console block. The fence is longer than any run of
    backticks inside, so nothing in it can close the block early."""
    lines = [line.rstrip() for line in
             (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    longest = max((len(run) for run in re.findall(r"`+", "\n".join(lines))), default=0)
    fence = "`" * max(3, longest + 1)
    return "\n".join([fence + LANGUAGE, *lines, fence])


def line_count(block: str) -> int:
    """The lines of code in a block made by as_code_block."""
    return max(0, block.count("\n") - 1)
