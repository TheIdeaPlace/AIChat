import json

import pytest

from thechatplace import transcript as t
from thechatplace.transcript import (TranscriptParser, TranscriptReader, parse_lines,
                                     read_transcript)

from records import (assistant_block, lines, other, peer_user, text_block, thinking_block,
                     tool_result, tool_use_block, user_blocks, user_text)


def kinds(tr, show_activity=False):
    return [m.kind for m in tr.visible(show_activity)]


def test_plain_conversation_string_and_block_content():
    tr = parse_lines(lines(
        user_text("Hello there"),
        assistant_block(text_block("Hi! How can I help?"), "msg_1"),
        user_blocks([{"type": "text", "text": "Second question"}]),
        assistant_block(text_block("Answer two"), "msg_2"),
    ))
    assert [m.list_line() for m in tr.visible()] == [
        "You: Hello there", "Claude: Hi! How can I help?",
        "You: Second question", "Claude: Answer two"]
    assert tr.unreadable_lines == 0


def test_split_assistant_records_with_one_message_id_merge():
    tr = parse_lines(lines(
        user_text("q"),
        assistant_block(thinking_block(), "msg_1"),
        assistant_block(text_block("Part one."), "msg_1"),
        assistant_block(text_block("Part two."), "msg_1"),
    ))
    assert kinds(tr) == ["user", "assistant"]
    assert tr.visible()[1].text == "Part one.\n\nPart two."


def test_tool_calls_and_results_are_activity_only():
    tr = parse_lines(lines(
        user_text("Run the tests"),
        assistant_block(text_block("Let me run them."), "msg_1"),
        assistant_block(tool_use_block("Bash", {"command": "pytest -q",
                                                "description": "Run tests"}, "toolu_9"),
                        "msg_1"),
        tool_result("toolu_9", "3 passed"),
        assistant_block(text_block("All three pass."), "msg_2"),
    ))
    assert kinds(tr) == ["user", "assistant", "assistant"]
    assert kinds(tr, True) == ["user", "assistant", "tool", "tool_result", "assistant"]
    tool = tr.visible(True)[2]
    assert tool.list_line() == "Tool: Bash: Run tests"
    assert tr.visible(True)[3].text == "Bash returned: 3 passed"


def test_text_after_a_tool_call_in_same_message_is_a_new_message():
    tr = parse_lines(lines(
        assistant_block(text_block("Before."), "msg_1"),
        assistant_block(tool_use_block("Read", {"file_path": "a.txt"}, "toolu_1"), "msg_1"),
        assistant_block(text_block("After."), "msg_1"),
    ))
    assert [m.text for m in tr.visible()] == ["Before.", "After."]


def test_question_card_and_answer_read_as_words():
    question = {"questions": [{
        "question": "Which colour?", "header": "Colour", "multiSelect": False,
        "options": [{"label": "Red", "description": "warm"},
                    {"label": "Blue", "description": ""}]}]}
    tr = parse_lines(lines(
        assistant_block(tool_use_block("AskUserQuestion", question, "toolu_q"), "msg_1"),
        tool_result("toolu_q", 'Your questions have been answered: "Which colour?"="Red"',
                    toolUseResult={"questions": [], "answers": {"Which colour?": "Red"}}),
    ))
    visible = tr.visible()
    assert [m.kind for m in visible] == [t.QUESTION, t.ANSWER]
    assert visible[0].text == "Which colour?\nOptions: Red (warm); Blue."
    assert visible[0].list_line() == "Claude asked: Which colour?"
    assert visible[1].list_line() == "You answered: Which colour? — Red"


def test_an_answer_of_several_lines_is_indented_under_its_question():
    """An answer typed with Shift+Enter (#591): its later lines are indented,
    so none stands alone with no question in front of it."""
    tr = parse_lines(lines(
        assistant_block(tool_use_block("AskUserQuestion", {"questions": []}, "toolu_q"), "msg_1"),
        tool_result("toolu_q", "Your questions have been answered.",
                    toolUseResult={"questions": [], "answers": {
                        "Which colour?": "Green\nwith stripes", "Size?": "Small"}}),
    ))
    answer = tr.visible()[-1]
    assert answer.kind == t.ANSWER
    assert answer.text == "Which colour? — Green\n    with stripes\nSize? — Small"


def test_question_answer_falls_back_to_result_text():
    tr = parse_lines(lines(
        assistant_block(tool_use_block("AskUserQuestion", {"questions": "bad"}, "q"), "m"),
        tool_result("q", "Your questions have been answered: blue"),
    ))
    assert tr.visible()[0].text.startswith("Claude asked a question")
    assert tr.visible()[1].text == "blue"


def test_permission_denial_is_shown():
    tr = parse_lines(lines(
        assistant_block(tool_use_block("Write", {"file_path": "x.txt"}, "toolu_w"), "m"),
        tool_result("toolu_w", "Claude requested permissions to write to x.txt, but you "
                               "haven't granted it yet.", is_error=True,
                    toolDenialKind="user-rejected"),
    ))
    visible = tr.visible()
    assert [m.kind for m in visible] == [t.DENIED]
    assert visible[0].list_line().startswith("Permission denied: Write: Claude requested")


def test_tool_error_without_denial_is_activity():
    tr = parse_lines(lines(
        assistant_block(tool_use_block("Bash", {"command": "false"}, "toolu_b"), "m"),
        tool_result("toolu_b", "exit 1", is_error=True),
    ))
    assert kinds(tr) == []
    assert tr.visible(True)[1].text == "Bash failed: exit 1"


def test_plan_error_interrupt():
    tr = parse_lines(lines(
        assistant_block(tool_use_block("ExitPlanMode", {"plan": "1. Do it"}, "p"), "m"),
        _api_error(),
        user_blocks([{"type": "text", "text": "[Request interrupted by user]"}]),
    ))
    assert kinds(tr) == [t.PLAN, t.ERROR, t.INTERRUPTED]
    assert tr.visible()[0].text == "1. Do it"


def _api_error():
    record = assistant_block(text_block("API Error: overloaded"), "m_err")
    record["isApiErrorMessage"] = True
    return record


def test_harness_events_meta_and_compaction_are_activity():
    tr = parse_lines(lines(
        user_text("<task-notification>\n<status>completed</status>\n</task-notification>"),
        user_text("Skill instructions here", isMeta=True),
        user_text("Earlier we did X", isCompactSummary=True),
        user_text("Real question"),
    ))
    assert kinds(tr) == [t.USER]
    activity = tr.visible(True)
    assert activity[0].kind == t.EVENT
    assert activity[0].text.startswith("task notification: completed")
    assert activity[1].kind == t.CONTEXT
    assert activity[2].text.startswith("Summary of the earlier conversation")


def test_system_reminder_is_stripped_from_user_text():
    tr = parse_lines(lines(user_text(
        "Fix it<system-reminder>internal</system-reminder>")))
    assert tr.visible()[0].text == "Fix it"


def test_sidechain_and_unknown_records_are_skipped_silently():
    side = user_text("subagent prompt")
    side["isSidechain"] = True
    tr = parse_lines(lines(
        other("attachment", attachment={"type": "x"}),
        other("custom-title", customTitle="t"),
        other("some-future-record", data=[1, 2]),
        side,
        user_text("Visible"),
    ))
    assert kinds(tr) == [t.USER]
    assert tr.unreadable_lines == 0


def test_malformed_lines_are_counted_not_raised():
    good = json.dumps(user_text("ok"))
    tr = parse_lines([
        "{not json", good, "[1,2,3]", "",
        json.dumps({"type": "user", "message": "not a dict"}),
        json.dumps({"type": "assistant", "message": {"content": 42}}),
        json.dumps({"type": "user", "message": {"content": {"odd": True}}}),
    ])
    assert kinds(tr) == [t.USER]
    assert tr.unreadable_lines == 5


def test_images_and_odd_blocks_do_not_crash():
    tr = parse_lines(lines(
        user_blocks([{"type": "image", "source": {}}, "stray string", {"type": "text"}]),
        assistant_block({"type": "redacted_thinking"}, "m"),
        assistant_block("not a dict", "m"),
    ))
    assert tr.visible()[0].text == "(image attached)"
    assert tr.unreadable_lines == 0


def test_last_reply():
    tr = parse_lines(lines(
        user_text("q"), assistant_block(text_block("final answer"), "m"),
        user_text("<ci-monitor-event>x</ci-monitor-event>")))
    assert tr.last_reply().text == "final answer"


def test_long_first_line_is_trimmed_and_full_text_kept():
    long = "word " * 200
    tr = parse_lines(lines(assistant_block(text_block(long + "\nsecond line"), "m")))
    message = tr.visible()[0]
    assert len(message.first_line()) <= 300
    assert message.full_text().startswith("Claude:\n")
    assert message.full_text().endswith("second line")


def test_empty_message_reads_empty():
    msg = t.ChatMessage(kind=t.USER, text="   ")
    assert msg.list_line() == "You: (empty)"


# -- reading files ------------------------------------------------------------


def test_reader_is_incremental_and_waits_for_whole_lines(tmp_path):
    path = tmp_path / "s.jsonl"
    first = json.dumps(user_text("one")) + "\n"
    path.write_text(first, encoding="utf-8")
    reader = TranscriptReader(path)
    assert reader.refresh() is True
    assert kinds(reader.transcript) == [t.USER]
    assert reader.refresh() is False

    partial = json.dumps(assistant_block(text_block("two"), "m"))
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(partial[:20])  # a line still being written
    assert reader.refresh() is False
    assert reader.transcript.unreadable_lines == 0
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(partial[20:] + "\n")
    assert reader.refresh() is True
    assert kinds(reader.transcript) == [t.USER, t.ASSISTANT]


def test_reader_merges_split_reply_across_refreshes(tmp_path):
    path = tmp_path / "s.jsonl"
    path.write_text(json.dumps(assistant_block(text_block("A"), "m1")) + "\n",
                    encoding="utf-8")
    reader = TranscriptReader(path)
    reader.refresh()
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(assistant_block(text_block("B"), "m1")) + "\n")
    assert reader.refresh() is True
    assert [m.text for m in reader.transcript.visible()] == ["A\n\nB"]


def test_reader_starts_over_when_file_shrinks(tmp_path):
    path = tmp_path / "s.jsonl"
    path.write_text("\n".join(lines(user_text("a"), user_text("b"))) + "\n", encoding="utf-8")
    reader = TranscriptReader(path)
    reader.refresh()
    path.write_text(json.dumps(user_text("c")) + "\n", encoding="utf-8")
    reader.refresh()
    assert [m.text for m in reader.transcript.visible()] == ["c"]


def test_reader_missing_file_is_not_an_error(tmp_path):
    reader = TranscriptReader(tmp_path / "gone.jsonl")
    assert reader.refresh() is False
    assert reader.transcript.messages == []


def test_reader_never_writes(tmp_path):
    path = tmp_path / "s.jsonl"
    path.write_text(json.dumps(user_text("a")) + "\n", encoding="utf-8")
    before = path.stat().st_mtime_ns, path.read_bytes()
    read_transcript(path)
    assert (path.stat().st_mtime_ns, path.read_bytes()) == before


def test_invalid_utf8_is_replaced_not_fatal(tmp_path):
    path = tmp_path / "s.jsonl"
    path.write_bytes(b'{"type":"user","message":{"content":"caf\xff"}}\n')
    tr = read_transcript(path)
    assert tr.visible()[0].text.startswith("caf")


def test_parser_state_survives_feeds():
    parser = TranscriptParser()
    parser.feed(lines(assistant_block(tool_use_block("AskUserQuestion", {
        "questions": [{"question": "Go?", "options": [{"label": "Yes"}]}]}, "q1"), "m")))
    parser.feed(lines(tool_result("q1", "Your questions have been answered: Yes")))
    assert [m.kind for m in parser.transcript.messages] == [t.QUESTION, t.ANSWER]


# -- messages from other sessions (#123) ----------------------------------------


def peer_attachment(name, body, delivery_id="d-1", **origin_extra):
    """A message from another session that arrived while Claude was working,
    shaped like Claude Code 2.1.286's (synthetic content)."""
    origin = {"kind": "peer", "from": "bridge:session_X", "name": name,
              "fromMode": "prompting", "body": body, **origin_extra}
    return other("attachment", attachment={
        "type": "queued_command", "commandMode": "prompt", "delivery_id": delivery_id,
        "prompt": f'<cross-session-message from="bridge:session_X" from-name="{name}">\n'
                  f"{body}\n</cross-session-message>",
        "origin": origin}, isMeta=True)


def test_peer_message_mid_turn_is_shown_from_its_session():
    tr = parse_lines(lines(
        user_text("Ask the Surface"),
        peer_attachment("Coordinating Agent", "Roll call: SURFACE-TEST."),
        assistant_block(text_block("It answered."), "msg_1"),
    ))
    assert [m.list_line() for m in tr.visible()] == [
        "You: Ask the Surface",
        "From Coordinating Agent: Roll call: SURFACE-TEST.",
        "Claude: It answered."]
    peer = tr.visible()[1]
    assert peer.kind == t.PEER and peer.sender == "Coordinating Agent"
    assert peer.key == "d-1" and not peer.is_activity
    assert peer.full_text() == "From Coordinating Agent:\nRoll call: SURFACE-TEST."
    # Arriving mid-turn, it isn't a turn of its own.
    assert tr.turns == 1


def test_peer_message_without_body_falls_back_to_the_prompt():
    record = peer_attachment("coordinate", "")
    record["attachment"]["origin"].pop("name")
    record["attachment"]["prompt"] = ('<cross-session-message from="bridge:session_Y" '
                                      'from-name="Mac test">\nPR is up\n</cross-session-message>')
    tr = parse_lines(lines(record))
    assert [m.list_line() for m in tr.visible()] == ["From Mac test: PR is up"]


def test_other_attachments_are_still_skipped():
    tr = parse_lines(lines(
        other("attachment", attachment={"type": "deferred_tools_record", "entries": []}),
        other("attachment", attachment={"type": "queued_command", "prompt": "typed later",
                                        "origin": {"kind": "human"}}),
        other("attachment", attachment="not a dict"),
    ))
    assert tr.visible(show_activity=True) == [] and tr.unreadable_lines == 0


def test_peer_message_that_starts_a_turn_is_not_shown_as_yours():
    tr = parse_lines(lines(
        user_text('<cross-session-message from="bridge:session_X" from-name="Hub &amp; co" '
                  'from-mode="prompting">\nPlease reply with your hostname.\n'
                  "</cross-session-message>"),
        assistant_block(text_block("TEST-HOST"), "msg_1"),
    ))
    assert [m.list_line() for m in tr.visible()] == [
        "From Hub & co: Please reply with your hostname.", "Claude: TEST-HOST"]
    # It started a turn, so changes Claude makes for it belong to that turn.
    assert tr.turns == 1


def test_peer_message_that_starts_a_turn_as_claude_code_2_1_333_writes_it():
    """0.6.7 bld12's real run: the record is marked isMeta and its text has
    a line of Claude Code's before the wrapper, so it was hidden context
    and the chat showed no "From" row. Its origin says what it is."""
    tr = parse_lines(lines(
        user_text("Reply with OK."),
        assistant_block(text_block("OK."), "msg_1"),
        peer_user("Review chat", "Is the build green?"),
        assistant_block(text_block("It is."), "msg_2"),
    ))
    assert [m.list_line() for m in tr.visible()] == [
        "You: Reply with OK.", "Claude: OK.",
        "From Review chat: Is the build green?", "Claude: It is."]
    peer = tr.visible()[2]
    assert peer.kind == t.PEER and peer.sender == "Review chat" and not peer.is_activity
    assert peer.full_text() == "From Review chat:\nIs the build green?"
    # It started a turn of its own, so Claude's changes for it go with it.
    assert tr.turns == 2 and peer.turn == 2
    assert tr.unreadable_lines == 0


def test_peer_origin_falls_back_to_the_wrapper_for_its_name_and_body():
    no_body = peer_user("Review chat", "Second ask")
    no_body["origin"].pop("body")
    no_name = peer_user("Hub &amp; co", "Third ask")
    no_name["origin"]["name"] = None
    nameless = peer_user("x", "Fourth ask")
    nameless["origin"].pop("name")
    nameless["message"]["content"] = ("Another Claude session sent a message:\n"
                                      '<cross-session-message from="uds:fake">\nFourth ask'
                                      "\n</cross-session-message>")
    blocks = peer_user("Block chat", "Fifth ask")
    blocks["message"]["content"] = [{"type": "text", "text": blocks["message"]["content"]}]
    tr = parse_lines(lines(no_body, no_name, nameless, blocks))
    assert [m.list_line() for m in tr.visible()] == [
        "From Review chat: Second ask", "From Hub & co: Third ask",
        "From another session: Fourth ask", "From Block chat: Fifth ask"]


def test_peer_origin_with_a_name_or_body_that_isnt_text_uses_the_wrapper():
    records = []
    for name, body in ((5, ["x"]), ({"n": 1}, None), (["a"], 7), ("  ", "   ")):
        record = peer_user("Wrapper name", "Wrapper body")
        record["origin"]["name"], record["origin"]["body"] = name, body
        records.append(record)
    tr = parse_lines(lines(*records))
    assert tr.unreadable_lines == 0
    assert [m.list_line() for m in tr.visible()] == ["From Wrapper name: Wrapper body"] * 4


def test_peer_body_read_from_the_wrapper_isnt_cut_at_a_tag_it_quotes():
    """With no origin.body the wrapper is read up to its last closing tag,
    as the wrapper alone always was: a message that quotes the tag, or
    holds another wrapper, keeps all its words."""
    quoting = peer_user("Review chat", "Close it with </cross-session-message> and go on.")
    quoting["origin"].pop("body")
    nested = peer_user("Review chat", 'Forwarding: <cross-session-message from="uds:other" '
                                      'from-name="Third chat">inner words</cross-session-message>'
                                      " and my own after.")
    nested["origin"].pop("body")
    with_body = peer_user("Review chat", "Quoted </cross-session-message> in the body.")
    tr = parse_lines(lines(quoting, nested, with_body))
    assert [m.text for m in tr.visible()] == [
        "Close it with </cross-session-message> and go on.",
        'Forwarding: <cross-session-message from="uds:other" from-name="Third chat">'
        "inner words</cross-session-message> and my own after.",
        "Quoted </cross-session-message> in the body."]
    assert [m.sender for m in tr.visible()] == ["Review chat"] * 3


def test_an_origin_the_app_doesnt_know_is_read_as_before_and_never_crashes():
    """Only origin.kind "peer" is another session's message. Anything else,
    whatever its shape, leaves the record what it was: hidden context when
    it's isMeta, your own message when it isn't."""
    odd = [{"kind": "something-new", "name": "Elsewhere"}, {"kind": 5}, {"kind": None}, {},
           "peer", ["peer"], 7, None]
    records = [user_text(f"context {i}", isMeta=True, origin=origin)
               for i, origin in enumerate(odd)]
    records += [user_text(f"typed {i}", origin=origin) for i, origin in enumerate(odd)]
    tr = parse_lines(lines(*records))
    assert tr.unreadable_lines == 0
    assert [m.list_line() for m in tr.visible()] == [f"You: typed {i}" for i in range(len(odd))]
    hidden = [m for m in tr.visible(show_activity=True) if m.kind == t.CONTEXT]
    assert [m.text for m in hidden] == [f"context {i}" for i in range(len(odd))]
    # A peer origin with nothing to say, or one that's Claude's own helper
    # reporting back (the attachment's rule), isn't a message from a chat.
    empty = peer_user("Review chat", "   ")
    empty["message"]["content"] = "Another Claude session sent a message:"
    helper = peer_user("general-purpose", "Report", senderTaskId="a6005b96fca1385c5")
    broken = peer_user("Review chat", "ok")
    broken["message"] = "not a dict"
    tr = parse_lines(lines(empty, helper))
    assert [m.kind for m in tr.visible(show_activity=True)] == [t.CONTEXT, t.CONTEXT]
    assert t.peer_message(broken) == ("Review chat", "ok")
    assert t.peer_message("not a record") is None and t.peer_message({}) is None


def test_older_peer_wrapper_with_name_and_encoded_body():
    tr = parse_lines(lines(user_text(
        '<cross-session-message from="local_1" name="Review session" encoded="1">\n'
        "a &lt; b &amp;&amp; c\n</cross-session-message>")))
    assert [m.list_line() for m in tr.visible()] == ["From Review session: a < b && c"]


def test_peer_without_a_name_is_from_another_session_not_an_address():
    tr = parse_lines(lines(user_text(
        '<cross-session-message from="bridge:session_Z">hi</cross-session-message>')))
    assert tr.visible()[0].list_line() == "From another session: hi"
    record = peer_attachment("", "hello")
    record["attachment"]["origin"]["from"] = r"uds:\\.\pipe\cc-msg-1"
    record["attachment"]["prompt"] = '<cross-session-message from="x">hello</cross-session-message>'
    tr = parse_lines(lines(record))
    assert tr.visible()[0].list_line() == "From another session: hello"


def test_subagent_handback_is_not_a_message_from_another_session():
    """Same attachment shape as a peer message, but it's Claude's own helper reporting."""
    handback = other("attachment", attachment={
        "type": "queued_command", "commandMode": "prompt", "delivery_id": "d-9",
        "prompt": '<agent-message from="a6005b96fca1385c5">\nReport text\n</agent-message>',
        "origin": {"kind": "peer", "from": "a6005b96fca1385c5", "name": "general-purpose",
                   "body": "Report text", "handback": True, "senderTaskId": "a6005b96"}},
        isMeta=True)
    no_flags = json.loads(json.dumps(handback))
    del no_flags["attachment"]["origin"]["handback"]
    del no_flags["attachment"]["origin"]["senderTaskId"]
    tr = parse_lines(lines(handback, no_flags))
    assert tr.visible(show_activity=True) == [] and tr.unreadable_lines == 0


def test_empty_peer_message_adds_nothing():
    tr = parse_lines(lines(
        user_text('<cross-session-message from="b"></cross-session-message>'),
        user_text('<cross-session-message from="b"><system-reminder>x</system-reminder>'
                  "</cross-session-message>"),
        peer_attachment("Mac", "   ")))
    assert tr.visible(show_activity=True) == [] and tr.turns == 0


def test_typed_text_starting_with_the_tag_is_still_yours():
    tr = parse_lines(lines(user_text("<cross-session-message>what is this tag?")))
    assert [m.kind for m in tr.visible(show_activity=True)] != [t.PEER]


def test_manual_compaction_and_command_output_are_visible_without_activity():
    from records import compact_boundary, command_stdout
    boundary = compact_boundary()
    boundary["timestamp"] = "2026-01-01T12:01:00Z"
    tr = parse_lines(lines(boundary,
        user_text('Synthetic summary', isCompactSummary=True, isVisibleInTranscriptOnly=True),
        user_text('<local-command-caveat>synthetic</local-command-caveat>', isMeta=True),
        user_text('<command-name>/compact</command-name> <command-message>compact</command-message>'),
        command_stdout('Compacted ')))
    assert kinds(tr) == [t.COMPACTION, t.COMMAND_OUTPUT]
    assert tr.visible()[0].text == 'Conversation compacted (you asked), from 968,000 to 9,000 tokens.'
    assert tr.visible()[1].text == 'Compacted'
    assert tr.visible()[1].label == 'Claude Code'
    assert tr.context_tokens == 9_000 and tr.compactions == 1
    assert tr.last_reply().text == 'Compacted'


def test_command_output_preserves_plain_content_and_does_not_count_a_user_turn():
    from records import command_stdout
    tr = parse_lines(lines(command_stdout('Context: <5%>'), command_stdout('')))
    assert [(m.kind, m.text) for m in tr.visible()] == [(t.COMMAND_OUTPUT, 'Context: <5%>')]
    assert tr.turns == 0


def test_same_size_and_growing_rewrites_replace_the_incremental_history(tmp_path):
    import os
    from records import compact_boundary, command_stdout
    path = tmp_path / 'synthetic.jsonl'

    def write(text, second):
        # Real rewrites happen at distinct times. Windows file times are
        # coarse, so back-to-back test writes can share one, and an
        # unchanged stat rightly skips the file (#275). Give each write its
        # own time, as Claude Code's writes have.
        path.write_text(text)
        os.utime(path, ns=(second * 1_000_000_000, second * 1_000_000_000))

    original = lines(user_text('First'))[0] + '\n'
    replacement = lines(user_text('Other'))[0] + '\n'
    assert len(original) == len(replacement)
    write(original, 1_800_000_000)
    reader = TranscriptReader(path)
    assert reader.refresh()
    write(replacement, 1_800_000_001)
    assert reader.refresh() and reader.transcript.visible()[0].text == 'Other'
    rewritten = '\n'.join(lines(compact_boundary(), command_stdout('Compacted'))) + '\n'
    assert len(rewritten) > len(replacement)
    write(rewritten, 1_800_000_002)
    assert reader.refresh()
    assert kinds(reader.transcript) == [t.COMPACTION, t.COMMAND_OUTPUT]
    assert reader.transcript.context_tokens == 9_000
    assert not reader.refresh()
    write('', 1_800_000_003)
    assert reader.refresh() and not reader.transcript.messages


def test_malformed_compaction_metadata_does_not_hide_the_boundary():
    record = {'type': 'system', 'subtype': 'compact_boundary',
              'compactMetadata': {'trigger': [], 'postTokens': True}}
    tr = parse_lines(lines(record))
    assert tr.visible()[0].kind == t.COMPACTION
    assert tr.context_tokens == 0 and not tr.unreadable_lines


def test_command_output_can_be_the_last_message_without_an_assistant_reply(tmp_path):
    from records import command_stdout
    path = tmp_path / 'synthetic.jsonl'
    path.write_text('\n'.join(lines(user_text('Earlier'), command_stdout('Context: 9,000 tokens'))) + '\n')
    last = t.last_message_from_tail(path)
    assert last.kind == t.COMMAND_OUTPUT and last.label == 'Claude Code'


def test_growing_rewrite_detects_changed_prefix_with_an_unchanged_old_tail(tmp_path):
    from records import command_stdout
    path = tmp_path / 'synthetic.jsonl'
    record = user_text('First' + 'x' * 10000)
    original = lines(record)[0] + '\n'
    path.write_text(original)
    reader = TranscriptReader(path)
    assert reader.refresh()
    rewritten = original.replace('First', 'Other')
    assert original[-4096:] == rewritten[-4096:]
    path.write_text(rewritten + lines(command_stdout('Context updated'))[0] + '\n')
    assert reader.refresh()
    assert reader.transcript.visible()[0].text.startswith('Other')
    assert reader.transcript.visible()[-1].kind == t.COMMAND_OUTPUT


def test_rewrite_to_only_unknown_records_clears_the_visible_history(tmp_path):
    path = tmp_path / 'synthetic.jsonl'
    path.write_text(lines(user_text('Earlier'))[0] + '\n')
    reader = TranscriptReader(path)
    assert reader.refresh()
    path.write_text('{"type":"future_record"}\n')
    assert reader.refresh() and not reader.transcript.messages


def test_local_stdout_and_stderr_strip_terminal_codes_and_bound_display():
    from records import command_stdout
    body = '\x1b[1mCost report.\x1b[0m ' + 'x' * 100000
    tr = parse_lines(lines(command_stdout(body), user_text(
        '<local-command-stderr>\x1b[31mCommand failed.\x1b[0m</local-command-stderr>')))
    assert kinds(tr) == [t.COMMAND_OUTPUT, t.COMMAND_ERROR]
    assert len(tr.visible()[0].text) <= t.MAX_COMMAND_OUTPUT
    assert tr.visible()[0].text.endswith('[Command output shortened for display.]')
    assert '\x1b' not in tr.visible()[0].text
    assert tr.visible()[1].text == 'Command failed.'
    assert tr.visible()[1].label == 'Claude Code error'


def test_unchanged_and_touched_transcripts_do_not_reparse_or_reopen_repeatedly(tmp_path, monkeypatch):
    import builtins
    import os
    path = tmp_path / 'synthetic.jsonl'
    path.write_text(lines(user_text('Earlier'))[0] + '\n')
    reader = TranscriptReader(path)
    assert reader.refresh()
    parser = reader._parser
    original, opens = builtins.open, []
    def opened(file, *args, **kwargs):
        if isinstance(file, (str, type(path))) and type(path)(file) == path:
            opens.append(True)
        return original(file, *args, **kwargs)
    monkeypatch.setattr(builtins, 'open', opened)
    assert not reader.refresh() and not opens
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1000000000))
    assert not reader.refresh() and reader._parser is parser
    assert len(opens) == 1
    assert not reader.refresh() and len(opens) == 1


def test_a_steering_row_says_where_the_message_is():
    from thechatplace.transcript import STEERING, TAIL_KINDS, ChatMessage
    row = ChatMessage(STEERING, "Also the docs", sender="waiting for Claude")
    assert row.list_line() == "Steering, waiting for Claude: Also the docs"
    assert STEERING in TAIL_KINDS


def test_a_message_taken_in_mid_turn_is_yours():
    # How Claude Code 2.1.296 records a steer taken in at the next step
    # (#238): no user record, only this attachment, in its place.
    tr = parse_lines(lines(
        user_text("Fix the tests"),
        other("attachment", attachment={"type": "queued_command", "commandMode": "prompt",
                                        "prompt": "Also update the README",
                                        "source_uuid": "s-1", "delivery_id": "d-1"}),
        assistant_block(text_block("Done, README too.")),
    ))
    assert [m.list_line() for m in tr.visible()] == [
        "You: Fix the tests", "You: Also update the README", "Claude: Done, README too."]


def test_other_queued_commands_without_an_origin_are_skipped():
    tr = parse_lines(lines(
        other("attachment", attachment={"type": "queued_command",
                                        "commandMode": "task-notification",
                                        "prompt": "<task-notification>done</task-notification>"}),
        other("attachment", attachment={"type": "queued_command", "commandMode": "prompt",
                                        "prompt": "   "}),
    ))
    assert tr.visible(show_activity=True) == []


def test_a_message_taken_in_mid_turn_stays_in_its_turn():
    # Part of the work it joined: Changes and the task list for that turn
    # still cover all of it (#410).
    tr = parse_lines(lines(
        user_text("Fix the tests"),
        other("attachment", attachment={"type": "queued_command", "commandMode": "prompt",
                                        "prompt": "Also update the README"}),
        assistant_block(text_block("Done.")),
    ))
    assert tr.turns == 1
    assert {m.turn for m in tr.visible()} == {1}


def test_harness_prompts_taken_in_mid_turn_are_not_yours():
    tr = parse_lines(lines(
        other("attachment", attachment={"type": "queued_command", "commandMode": "prompt",
                                        "prompt": "<ci-monitor-event>checks passed</ci-monitor-event>"}),
        other("attachment", attachment={"type": "queued_command", "commandMode": "prompt",
                                        "prompt": '<agent-message from="helper">report</agent-message>'}),
    ))
    shown = tr.visible(show_activity=True)
    assert [m.kind for m in shown] == ["event"]
    assert tr.turns == 0


def test_a_message_taken_in_first_in_what_is_readable_starts_turn_one():
    tr = parse_lines(lines(
        other("attachment", attachment={"type": "queued_command", "commandMode": "prompt",
                                        "prompt": "Also update the README"}),
        assistant_block(text_block("Done.")),
    ))
    assert tr.turns == 1 and {m.turn for m in tr.visible()} == {1}


def test_your_words_starting_with_some_other_tag_still_show():
    tr = parse_lines(lines(
        user_text("Fix the tests"),
        other("attachment", attachment={"type": "queued_command", "commandMode": "prompt",
                                        "prompt": '<my-widget class="x"> renders wrong'}),
    ))
    assert [m.kind for m in tr.visible()] == ["user", "user"]


def _relocated(folder):
    """The record Claude Code writes when it moves a chat (seen in a real run)."""
    return {"type": "relocated", "sessionId": "s", "relocatedCwd": str(folder)}


def _write(path, records):
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


def test_latest_relocation_finds_where_claude_moved_the_chat(tmp_path):
    # #561: from Claude Code's own record of the move, with the ordinary
    # records that follow it in a real transcript.
    start = tmp_path / "Start"
    moved = start / ".claude" / "worktrees" / "wt1"
    path = tmp_path / "t.jsonl"
    first = user_text("Make a worktree", cwd=str(start), entrypoint="sdk-cli")
    _write(path, [first])
    assert t.latest_relocation(path) == ""
    records = [first, _relocated(moved), user_text("next", cwd=str(moved), entrypoint="sdk-cli"),
               user_text("more", cwd=str(moved / "sub"), entrypoint="sdk-cli")]
    _write(path, records)
    assert t.latest_relocation(path) == str(moved)
    # Moved back out, with ordinary records after it: still found.
    records += [_relocated(start), user_text("back", cwd=str(start), entrypoint="sdk-cli"),
                {"type": "system", "subtype": "stop_hook_summary", "cwd": str(start)}]
    _write(path, records)
    assert t.latest_relocation(path) == str(start)
    assert t.latest_relocation(tmp_path / "missing.jsonl") == ""


def test_a_worktree_folder_in_cwd_alone_isnt_a_move(tmp_path):
    # A chat started in a worktree's subfolder, or one where Claude only ran
    # cd into a worktree, writes that cwd without Claude Code moving it.
    folder = tmp_path / "Repo" / ".claude" / "worktrees" / "wt1" / "src"
    path = tmp_path / "t.jsonl"
    _write(path, [user_text("hi", cwd=str(folder), entrypoint="sdk-cli"),
                  {"type": "system", "cwd": str(folder.parent)}])
    assert t.latest_relocation(path) == ""


def test_a_move_far_back_is_found_past_the_short_read(tmp_path):
    moved = tmp_path / "Repo" / ".claude" / "worktrees" / "wt1"
    path = tmp_path / "t.jsonl"
    padding = [user_text("x" * 2000, cwd=str(moved), entrypoint="sdk-cli") for _ in range(60)]
    _write(path, [_relocated(moved), *padding])
    assert path.stat().st_size > 64 * 1024
    assert t.latest_relocation(path) == str(moved)
    assert t.latest_relocation(path, tails=(1024,)) == ""  # past what's read: not guessed


# -- what Claude Code saved a chat as having cost (#960) -------------------------------------


def _cost_line(total, tokens=100, model="claude-opus-5-5", **extra):
    return json.dumps({"type": "cost-state", "sessionId": "s", "totalCostUSD": total,
                       "modelUsage": {model: {"inputTokens": tokens, "outputTokens": 1,
                                              "cacheReadInputTokens": 2,
                                              "cacheCreationInputTokens": 3,
                                              "thinkingTokens": 50, "costUSD": total}},
                       **extra})


def test_saved_cost_is_the_newest_one_however_far_back(tmp_path):
    path = tmp_path / "c.jsonl"
    filler = json.dumps({"type": "user", "message": {"content": "x" * 300}})
    path.write_text("\n".join([_cost_line(22.36), filler, _cost_line(122.69, 700)]
                              + [filler] * 40) + "\n", encoding="utf-8")
    for block in (7, 64, 1000, 1024 * 1024):       # lines cut anywhere by a block's edge
        assert t.saved_cost(path, block) == (122.69, {"claude-opus-5-5": 122.69}, 706)


def test_saved_cost_ignores_text_about_one_and_damaged_ones(tmp_path):
    path = tmp_path / "c.jsonl"
    quoted = json.dumps({"type": "user", "message": {"content": _cost_line(9.0)}})
    named = json.dumps({"type": "other", "name": "cost-state", "totalCostUSD": 8.0})
    bad = [_cost_line(x) for x in (-1, None, True, "5", float("nan"), float("inf"))]
    path.write_text("\n".join([_cost_line(1.5), quoted, named, *bad, _cost_line(7.0)[:60]]),
                    encoding="utf-8")
    assert t.saved_cost(path)[0] == 1.5


def test_saved_cost_with_nothing_to_read_is_none(tmp_path):
    path = tmp_path / "c.jsonl"
    assert t.saved_cost(path) is None
    path.write_text("", encoding="utf-8")
    assert t.saved_cost(path) is None
    path.write_text('{"type": "cost-state", "totalCostUSD": 2, "modelUsage": []}\n', encoding="utf-8")
    assert t.saved_cost(path) == (2.0, {}, None)     # a cost, but no tokens to match by


def _timed(*rows):
    from thechatplace.transcript import ChatMessage
    return [ChatMessage(kind, "x", f"2026-12-30T{at}Z" if at else "", turn=turn)
            for kind, at, turn in rows]


@pytest.mark.parametrize("rows, seconds", [
    ([("user", "10:00:00", 1), ("tool", "10:01:00", 1), ("assistant", "10:02:30", 1)], 150),
    # The last turn's only, and not the output of a command you ran after it.
    ([("user", "09:00:00", 1), ("assistant", "09:30:00", 1), ("user", "10:00:00", 2),
      ("assistant", "10:00:05", 2), ("command_output", "11:00:00", 2)], 5),
    # A timer woke Claude an hour after its reply: how long isn't known.
    ([("user", "10:00:00", 1), ("assistant", "10:01:00", 1), ("event", "11:01:00", 1),
      ("assistant", "11:02:00", 1)], 0),
    ([("user", "", 1), ("assistant", "10:01:00", 1)], 0),
    ([("user", "10:00:00", 1)], 0),
    ([], 0),
])
def test_a_turns_length_from_its_messages(rows, seconds):
    from thechatplace.transcript import turn_length_ms
    assert turn_length_ms(_timed(*rows), rows[-1][2] if rows else 0) == seconds * 1000


def test_a_turns_length_as_claude_code_writes_it():
    parser = TranscriptParser()

    def feed(**record):
        parser.feed([json.dumps(record)])
    feed(type="user", uuid="u1", message={"role": "user", "content": "Go"})
    feed(type="system", subtype="turn_duration", durationMs=65_000)
    assert parser.transcript.turn_ms == 65_000 and len(parser.transcript.messages) == 1
    feed(type="user", uuid="u2", message={"role": "user", "content": "Again"})
    assert parser.transcript.turn_ms == 0
