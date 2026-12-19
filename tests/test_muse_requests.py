"""What a Muse Code permission request says it is for (#701 review, point 6).

Every request was announced as "asks permission to run", whether Muse Code
wanted to write a file or connect to a site. Each now says what it would do
(run, read, write, connect, control, use) and names the tool, from Muse
Code's own subject kinds (MSP's ApprovalSubject: shell, fileAccess, network,
unixSocket, process, tool, computerUseTakeover; others are shown generally).
Synthetic requests only, shaped like installed 1.5.0's approval/listPending.
"""
import pytest

from test_muse_execution import NATIVE_ID, approval as raw_approval
from test_muse_sounds import Window

from thechatplace.providers import muse
from thechatplace.providers.muse import approvals_from_muse


def pending(subject, tool):
    raw = dict(raw_approval(), subject=subject, toolName=tool)
    return approvals_from_muse({"approvals": [raw], "userInputs": []}, NATIVE_ID)[0]


CASES = [
    ({"kind": "shell", "command": "git status"}, "powershell",
     "asks to run a command, using powershell: git status",
     "Muse Code wants to run a command, using powershell"),
    ({"kind": "fileAccess", "access": "write", "path": "src/synthetic.py", "toolName": "write_file"},
     "write_file", "asks to write src/synthetic.py, using write_file",
     "Muse Code wants to write a file, using write_file"),
    ({"kind": "fileAccess", "access": "read", "path": "notes/synthetic.md", "toolName": "read_file"},
     "read_file", "asks to read notes/synthetic.md, using read_file",
     "Muse Code wants to read a file, using read_file"),
    ({"kind": "network", "host": "example.invalid", "port": 443, "protocol": "https",
      "toolName": "web_fetch"}, "web_fetch",
     "asks to connect to example.invalid on port 443, using web_fetch",
     "Muse Code wants to connect to the network, using web_fetch"),
    ({"kind": "network", "host": "example.invalid", "toolName": "web_fetch"}, "web_fetch",
     "asks to connect to example.invalid, using web_fetch",
     "Muse Code wants to connect to the network, using web_fetch"),
    ({"kind": "unixSocket", "path": "/run/synthetic.sock", "toolName": "socket_tool"},
     "socket_tool", "asks to connect to the local socket /run/synthetic.sock, using socket_tool",
     "Muse Code wants to connect to a local socket, using socket_tool"),
    ({"kind": "process", "target": "synthetic-server (process 42)", "access": "control",
      "toolName": "process_tool"}, "process_tool",
     "asks to control synthetic-server (process 42), using process_tool",
     "Muse Code wants to control a process, using process_tool"),
    ({"kind": "tool", "toolName": "synthetic_lookup"}, "synthetic_lookup",
     "asks to use the tool synthetic_lookup", "Muse Code wants to use a tool"),
    ({"kind": "computerUseTakeover", "toolName": "computer"}, "computer",
     "asks to take over computer use, using computer",
     "Muse Code wants to take over computer use, using computer"),
    # A kind this app doesn't know yet: said generally, never as something
    # it isn't, and still with the tool.
    ({"kind": "somethingNew", "target": "synthetic thing", "toolName": "new_tool"}, "new_tool",
     "asks permission for synthetic thing, using new_tool",
     "Muse Code asks permission, using new_tool"),
]


@pytest.mark.parametrize("subject,tool,words,heading", CASES,
                         ids=[case[0]["kind"] + "-" + case[0].get("access", "") for case in CASES])
def test_a_request_says_what_it_would_do_and_with_which_tool(subject, tool, words, heading):
    request = pending(subject, tool)
    assert muse.request_words(request) == words
    assert muse.request_heading(request) == heading


def test_the_tool_comes_from_the_subject_when_the_request_has_none():
    raw = dict(raw_approval(), subject={"kind": "fileAccess", "access": "write",
                                        "path": "a.txt", "toolName": "write_file"})
    raw.pop("toolName")
    request = approvals_from_muse({"approvals": [raw], "userInputs": []}, NATIVE_ID)[0]
    assert muse.request_words(request) == "asks to write a.txt, using write_file"


def test_control_characters_are_shown_escaped():
    """Muse Code sends a socket path unescaped: a control character in it
    is shown as an escape, never passed to the screen or the speech."""
    request = pending({"kind": "unixSocket", "path": "/run/a\x1b[2Jb.sock",
                       "toolName": "socket_tool"}, "socket_tool")
    for text in (muse.request_words(request), request.summary):
        assert "\x1b" not in text and "\\x1b" in text
    request = pending({"kind": "unixSocket", "path": "/run/a\x9bb.sock",
                       "toolName": "socket_tool"}, "socket_tool")  # a C1 control too
    assert "\x9b" not in request.summary and "\\x9b" in request.summary


def test_a_process_request_says_control_only_for_control():
    """Muse Code lists only "control" for a process; another access would be
    said generally, not as control."""
    request = pending({"kind": "process", "target": "synthetic-server", "access": "inspect",
                       "toolName": "process_tool"}, "process_tool")
    assert muse.request_words(request) == "asks permission for synthetic-server, using process_tool"
    assert muse.request_heading(request) == "Muse Code asks permission, using process_tool"


def test_the_decision_record_says_what_the_request_was():
    """What was allowed or denied, in the announcement's words, not only the
    path or command."""
    request = pending({"kind": "fileAccess", "access": "write", "path": "src/synthetic.py",
                       "toolName": "write_file"}, "write_file")
    text = muse.approval_decision_text(request, "grant")
    assert text.splitlines()[0] == "Allowed the request"
    assert "Request: Muse Code asks to write src/synthetic.py, using write_file" in text
    # Lists Approvals reads the path or command back from "Summary:", to show
    # and copy: kept, or its row lost what was allowed.
    from thechatplace import approvals
    parsed = approvals.parse("muse:permission-1", text)
    assert parsed.command == "src/synthetic.py"


def test_a_request_without_a_subject_is_said_generally():
    """A request made some other way (a test's stand-in, an older caller)
    has no subject or tool: said generally, not an error."""
    from types import SimpleNamespace
    request = SimpleNamespace(kind="approval", summary="Synthetic command")
    assert muse.request_words(request) == "asks permission for Synthetic command"
    assert muse.request_heading(request) == "Muse Code asks permission"


def test_a_questions_text_is_shown_escaped_but_kept_as_given_for_the_answer():
    raw = {"sessionId": NATIVE_ID, "userInputId": "question-1", "questions": [
        {"id": "folder", "question": "Which\x1b[2J folder?", "selection": {"mode": "single"},
         "options": [{"label": "One\x07"}, {"label": "Two"}]}]}
    request = approvals_from_muse({"approvals": [], "userInputs": [raw]}, NATIVE_ID)[0]
    assert "\x1b" not in request.summary and "\\x1b" in request.summary
    # Answers are checked against Muse Code's own labels: kept as given.
    assert request.questions[0]["options"][0]["label"] == "One\x07"


def test_the_announcement_notification_and_status_say_it():
    w = Window()
    notes, statuses = [], []
    w._notify = lambda key, title, text, needs_you=False: notes.append(text)
    w._status = statuses.append
    request = pending({"kind": "fileAccess", "access": "write", "path": "src/synthetic.py",
                       "toolName": "write_file"}, "write_file")
    w.update(state="waiting", pending=(request,))
    said = "Muse Code asks to write src/synthetic.py, using write_file"
    assert said in w.said[0] and "asks permission to run" not in w.said[0]
    assert said in statuses[0]
    assert notes == [said + "."]
