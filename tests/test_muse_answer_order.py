"""Answer opens the open chat's request first (#701 review, December 30,
point 3). With a Claude chat open and waiting, and another chat's Muse Code
request also waiting, Answer opens the open chat's, as it does when the other
chat is Codex's. Drives MainFrame.on_answer in a stand-in. Synthetic only."""
from types import SimpleNamespace

import pytest

pytest.importorskip("wx")

from thechatplace.own_store import OwnSession  # noqa: E402
from thechatplace.ui.main_frame import MainFrame  # noqa: E402

CLAUDE_ID = "019a84c2-a1f0-7e3b-9c1e-0000000c1a0d"
MUSE_ID = "019a84c2-a1f0-7e3b-9c1e-00000000c0de"


class Window:
    on_answer = MainFrame.on_answer
    _next_waiting_session = MainFrame._next_waiting_session

    def __init__(self, open_claude=True):
        self.muse = OwnSession(MUSE_ID, "Synthetic Muse", r"C:\work", provider="muse", started=True)
        claude = OwnSession(CLAUDE_ID, "Synthetic Claude", r"C:\work", started=True)
        self._open = claude.to_info() if open_claude else None
        self._pending = {CLAUDE_ID: [SimpleNamespace(summary=lambda: "Synthetic permission")]}
        self._muse_approvals = {(MUSE_ID, "permission-1", None): SimpleNamespace(native_id=MUSE_ID)}
        self._codex_states = {}
        self.store = SimpleNamespace(get=lambda ident, provider=None: self.muse)
        self.opened = []

    def _command_chat(self):
        return self._open  # no Express here

    def _agent_conversation(self, info=None):
        return None

    def _answer_claude(self, session_id):
        self.opened.append(("claude", session_id))

    def _answer_muse_owned(self, info, approval):
        self.opened.append(("muse", info.cli_session_id))

    def _feedback(self, text):
        self.opened.append(("said", text))


def test_the_open_claude_chats_request_comes_before_another_chats_muse_request():
    w = Window()
    w.on_answer()
    assert w.opened == [("claude", CLAUDE_ID)]


def test_with_no_chat_open_a_waiting_muse_request_is_still_opened():
    w = Window(open_claude=False)
    w.on_answer()
    assert w.opened == [("muse", MUSE_ID)]
