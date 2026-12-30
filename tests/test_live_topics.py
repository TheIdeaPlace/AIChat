"""Topics (#780) against the real Claude Code: a new topic doesn't know what
the one before it was told, going on in it does, and both are read as one chat.

Skipped unless TCP_LIVE_TOPICS=1. Four short turns on Haiku, on the signed-in
subscription. No window. The transcripts it makes are deleted after."""
import os
import shutil
import uuid

import pytest

from thechatplace import platform_paths
from thechatplace.claude_cli import TurnRunner, build_new_command, build_resume_command
from thechatplace.own_store import OwnSession, OwnSessionStore
from thechatplace.providers.claude import ClaudeConversations
from thechatplace.transcript import TOPIC, USER

pytestmark = pytest.mark.skipif(os.environ.get("TCP_LIVE_TOPICS") != "1",
                                reason="live topics check: set TCP_LIVE_TOPICS=1")


def turn(command, cwd, prompt):
    events = []
    runner = TurnRunner(command, cwd, prompt, events.append)
    runner.start()
    runner.join(180)
    last = events[-1]
    assert last.kind == "finished" and not last.is_error, last
    return last.text


def test_a_new_topic_starts_clean_and_carries_on(tmp_path):
    claude = platform_paths.find_claude().path
    store = OwnSessionStore(tmp_path / "own.json")
    first, second = str(uuid.uuid4()), str(uuid.uuid4())
    cwd = str(tmp_path)
    store.add(OwnSession(first, "Topics check", cwd, model="haiku"))
    folders = set()
    try:
        turn(build_new_command(claude, first, "Topics check", "manual", "haiku"), cwd,
             "The code word is marmalade. Reply with only: noted")
        folders.add(platform_paths.transcript_path(cwd, first).parent)
        store.update(first, started=True)
        store.start_topic(first, second)
        ask = ("Earlier in this conversation, did I give you a code word? Reply with the word, "
               "or with only: none")
        said = turn(build_new_command(claude, second, "Topics check", "manual", "haiku"), cwd, ask)
        assert "marmalade" not in said.lower()
        said = turn(build_resume_command(claude, second, "manual", {second}, set(), "haiku"),
                    cwd, "What was the very first thing I asked you here? One short sentence.")
        assert "code word" in said.lower()
        # Back to the first (#780): it knows its own words, and not the second's.
        store.update(second, started=True)
        store.return_to_topic(second, first)
        own = store.get(first)
        said = turn(build_resume_command(claude, first, own.permission_mode, {first, second},
                                         set(), "haiku", options=own.chat_options()), cwd,
                    "Reply with the code word I gave you, then how many questions I have asked "
                    "you before this one: none, one or two.")
        assert "marmalade" in said.lower() and "two" not in said.lower()
        reader = ClaudeConversations().open_reader(store.get(first).to_info())
        reader.refresh()
        messages = reader.transcript.messages
        assert [m.topic for m in messages if m.kind == TOPIC] == [second, first]
        assert [m.topic for m in messages if m.kind == USER] == [second, second, first, first]
    finally:
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)  # this test's own project folder
