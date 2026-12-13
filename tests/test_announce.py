

def test_unavailable_status_does_not_announce_a_finished_turn():
    from thechatplace.sessions import STATUS_UNAVAILABLE
    from thechatplace.announce import turn_end_text
    assert turn_end_text('Fixture', STATUS_UNAVAILABLE, '', 'Old reply', 'full') is None


def test_a_waiting_detail_that_ends_in_a_full_stop_is_said_with_one():
    """#291: "needs you: <detail>." must not come out with two full stops."""
    from thechatplace.announce import turn_end_text
    from thechatplace.sessions import NEEDS_YOU
    assert turn_end_text('Fixture', NEEDS_YOU, 'Approve the edit.', '', 'full') == (
        'Fixture needs you: Approve the edit.')


def test_a_waiting_question_is_said_without_a_full_stop_after_its_question_mark():
    from thechatplace.announce import turn_end_text
    from thechatplace.sessions import NEEDS_YOU
    assert turn_end_text('Fixture', NEEDS_YOU, 'Claude asks: Which file?', '', 'full') == (
        'Fixture needs you: Claude asks: Which file?')
    assert turn_end_text('Fixture', 'idle', '', '', 'full') == 'Fixture finished.'


def test_a_send_on_api_credits_says_so_in_its_read_back_and_names_the_chat():
    # #663: "on API credits" is part of the read-back, said once the message
    # really went; with no read-back, the notice alone names the chat.
    from thechatplace.announce import api_sent_text, sent_text
    assert sent_text('Budget', 'Add the totals.', 'full', True, api=True) == (
        'Sent on API credits to Budget: Add the totals.')
    assert sent_text('Budget', 'Add the totals.', 'full', False, api=True) == (
        'Sent on API credits to Budget.')
    assert sent_text('Budget', 'Add the totals.', 'silent', True, api=True) == (
        'Sent on API credits to Budget.')
    assert sent_text('Budget', 'x', 'full', True, queued=True, api=True) == (
        'Sent on API credits to Budget.')
    assert api_sent_text('Budget') == 'Sent on API credits to Budget.'
    # The subscription's are as they were.
    assert sent_text('Budget', 'Add the totals.', 'full', True) == 'Sent to Budget: Add the totals.'
    assert sent_text('Budget', 'x', 'full', False) == 'Sent. Budget is working.'


def test_messages_given_back_say_what_they_were_and_whether_thats_certain():
    # #663: a Send Now comes back on Stop as a steer does; without Claude
    # Code's echoes, whether it went in can't be told, and that's said.
    from thechatplace.announce import API_SENDING, untaken_text
    assert untaken_text('Budget', ['steer']) == (
        "Your steered message for Budget wasn't taken in. It's back in the message box.")
    assert untaken_text('Budget', ['now']) == (
        "Your Send Now message for Budget wasn't taken in. It's back in the message box.")
    assert untaken_text('Budget', ['steer', 'now']) == (
        "Your 2 messages for Budget weren't taken in. They're back in the message box.")
    assert untaken_text('Budget', ['steer'], sure=False) == (
        "Your steered message for Budget may not have been taken in. "
        "It's back in the message box.")
    assert untaken_text('Budget', ['now', 'now'], sure=False) == (
        "Your 2 messages for Budget may not have been taken in. They're back in the message box.")
    assert API_SENDING == "Sending on API credits…"


REPLY_WITH_HEADING = ("## What changed\nThe upload test failed one run in ten. It retries now.\n\n"
                      "## Next\nShip it.")


def test_a_reply_starting_with_a_heading_is_announced_with_a_stop_after_it():
    """#744: the heading ran into the text after it, and its #s were said."""
    from thechatplace.announce import reply_text, turn_end_text, aside_text, peer_text
    from thechatplace.speech import strip_for_speech
    summary = reply_text('Uploads', REPLY_WITH_HEADING, 'summary')
    assert summary == ('Uploads replied: What changed. The upload test failed one run in ten. '
                       '16 words.')  # the #s aren't words
    full = reply_text('Uploads', REPLY_WITH_HEADING, 'full')
    assert '#' not in full
    assert ' '.join(strip_for_speech(full).split()) == (
        'Uploads replied. What changed. The upload test failed one run in ten. It retries now. '
        'Next. Ship it.')
    assert turn_end_text('Uploads', 'idle', '', REPLY_WITH_HEADING, 'summary') == (
        'Uploads finished. What changed. The upload test failed one run in ten.')
    assert '#' not in turn_end_text('Uploads', 'idle', '', REPLY_WITH_HEADING, 'full')
    assert aside_text(REPLY_WITH_HEADING, 'summary').startswith('Answer: What changed. The upload')
    assert peer_text('Uploads', 'Laptop', REPLY_WITH_HEADING, 'summary') == (
        'Uploads: message from Laptop: What changed. The upload test failed one run in ten.')


MARKED_ANSWER = ("## Summary\nThe **retry timer** now starts in `on_connect`.\n\n"
                 "- First point: the socket opens first.\n- Second point: a test covers it.\n\n"
                 "```python\ntimer.start()\nwait()\n```\n\nDone.")


def test_ask_asides_answer_is_spoken_in_the_words_a_reply_is_announced_in():
    """0.6.7 bld04's acceptance test (#870): Ask Aside's spoken answer kept
    its list dashes and line breaks and said "Code block omitted", while the
    reply announcement of the same text was in words."""
    from thechatplace.announce import aside_text, reply_text
    full = aside_text(MARKED_ANSWER, 'full')
    assert full == ('Answer. Summary. The retry timer now starts in on_connect. '
                    'First point: the socket opens first. Second point: a test covers it. '
                    'Code block, Python, 2 lines. Done.')
    # Word for word what the reply announcement says after its own start.
    assert full[len('Answer. '):] == (
        reply_text('Uploads', MARKED_ANSWER, 'full')[len('Uploads replied. '):])
    for mark in ('\n', '- ', '**', '`', '#', 'omitted'):
        assert mark not in full
    summary = aside_text(MARKED_ANSWER, 'summary')
    assert summary.startswith('Answer: Summary. The retry timer now starts in on_connect. ')
    assert summary[len('Answer: '):] == (
        reply_text('Uploads', MARKED_ANSWER, 'summary')[len('Uploads replied: '):])
    # A list first: no dash before its first item.
    assert aside_text('- One thing.\n- Another.', 'summary').startswith('Answer: One thing. ')
    assert aside_text('- One thing.\n- Another.', 'full') == 'Answer. One thing. Another.'
    assert aside_text('  ', 'full') is None and aside_text('Yes.', 'silent') is None
    # At the summary level a code block is still "Code block omitted"; whole,
    # it says what it is.
    code = '```python\ntimer.start()\nwait()\n```'
    assert aside_text(code, 'summary') == 'Answer: Code block omitted. 4 words.'
    assert aside_text(code, 'full') == 'Answer. Code block, Python, 2 lines.'


def test_an_answer_or_reply_of_only_marks_is_its_start_alone():
    """#870's review: "---" was spoken as "Answer." with a space after it,
    and "Answer:  1 words." at the summary level. Nothing is left to say
    once the marks are gone, so it's the start alone, as for a reply."""
    from thechatplace.announce import aside_text, reply_text
    for level in ('full', 'summary'):
        assert aside_text('---', level) == 'Answer.'
        assert reply_text('Uploads', '---', level) == 'Uploads replied.'
        assert reply_text('Uploads', '---', level, woke=True) == 'Uploads, scheduled check.'
        assert reply_text('Uploads', '---', level, remote=True) == (
            'Uploads replied over Remote Control.')
        assert reply_text('Uploads', '---', level, cost='6 cents') == 'Uploads replied, 6 cents.'
    # One word is one word.
    assert aside_text('Yes.', 'summary') == 'Answer: Yes. 1 word.'
    assert reply_text('Uploads', 'Yes.', 'summary') == 'Uploads replied: Yes. 1 word.'


def test_a_reply_over_remote_control_and_a_scheduled_checks_answer_are_in_a_replys_words():
    """#870's review: both, new in 0.6.7, spoke a whole reply as written,
    list dashes, line breaks and code included, and their first sentence
    with its marks. They're in the words every other reply is announced in."""
    from thechatplace.announce import reply_text
    rest = ('Summary. The retry timer now starts in on_connect. '
            'First point: the socket opens first. Second point: a test covers it. '
            'Code block, Python, 2 lines. Done.')
    assert reply_text('PR 749', MARKED_ANSWER, 'full', woke=True) == (
        f'PR 749, scheduled check: {rest}')
    assert reply_text('PR 118', MARKED_ANSWER, 'full', remote=True) == (
        f'PR 118 replied over Remote Control. {rest}')
    assert reply_text('PR 118', MARKED_ANSWER, 'full') == f'PR 118 replied. {rest}'
    first = 'Summary. The retry timer now starts in on_connect.'
    plain = reply_text('PR 118', MARKED_ANSWER, 'summary')
    count = plain[len(f'PR 118 replied: {first} '):]
    assert count.endswith(' words.')
    assert reply_text('PR 749', MARKED_ANSWER, 'summary', woke=True, cost='6 cents') == (
        f'PR 749, scheduled check, 6 cents: {first} {count}')
    assert reply_text('PR 118', MARKED_ANSWER, 'summary', remote=True) == (
        f'PR 118 replied over Remote Control: {first} {count}')
    # A list first: no dash before its first item, whole or in summary.
    for kind in ({'woke': True}, {'remote': True}):
        assert '- ' not in reply_text('PR 1', '- One thing.\n- Another.', 'full', **kind)
        assert '- ' not in reply_text('PR 1', '- One thing.\n- Another.', 'summary', **kind)


def test_first_sentence_with_a_heading():
    from thechatplace.announce import first_sentence
    # The first sentence after a heading comes with it, if there's room.
    assert first_sentence(REPLY_WITH_HEADING) == (
        'What changed. The upload test failed one run in ten.')
    assert first_sentence('## What changed\n\n## Details\nAll of it.') == (
        'What changed. Details. All of it.')
    assert first_sentence('# Done!') == 'Done!'
    assert first_sentence('## \nJust text.') == 'Just text.'  # an empty heading
    # No room for the next sentence: the heading alone, then cut if too long.
    assert first_sentence('## What changed\nThe upload test.', limit=30) == 'What changed.'
    assert first_sentence('## ' + 'word ' * 60, limit=40).endswith('…')
    # Not a heading: as before. Indented four spaces is code, not a heading.
    assert first_sentence('#744 is fixed. More.') == '#744 is fixed.'
    assert first_sentence('     # comment\nrest of it.') == '# comment rest of it.'
    # Windows line ends, and a heading in bold.
    assert first_sentence('\r\n## Title ##\r\nBody text.') == 'Title. Body text.'
    assert first_sentence('## **Bold**\nx') == '**Bold.** x'  # speech drops the marks
