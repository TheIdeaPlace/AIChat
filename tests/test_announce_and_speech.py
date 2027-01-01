import json
import re
import time
from random import Random
from dataclasses import fields as dataclasses_fields

import pytest

from thechatplace import announce
from thechatplace.sessions import IDLE, NEEDS_YOU
from thechatplace.speech import (ANNOUNCE_FULL, ANNOUNCE_SILENT, ANNOUNCE_SUMMARY,
                                 SpeechSettings, strip_for_speech)
from thechatplace.ui_text import shortcuts_text


def test_reply_levels():
    reply = "Done. The build passes now. Three files changed."
    assert announce.reply_text("Build", reply, ANNOUNCE_FULL) == f"Build replied. {reply}"
    assert announce.reply_text("Build", reply, ANNOUNCE_SUMMARY) == \
        "Build replied: Done. 8 words."
    assert announce.reply_text("Build", reply, ANNOUNCE_SILENT) is None
    assert announce.reply_text("Build", "  ", ANNOUNCE_FULL) is None


def test_a_reply_announced_has_no_markdown_marks():
    """#859: the status bar shows the announcement; it showed "**2 lines**"."""
    reply = "Got it. You sent **2 lines** in `one` go."
    assert announce.reply_text("Build", reply, ANNOUNCE_FULL) == (
        "Build replied. Got it. You sent 2 lines in one go.")
    assert announce.reply_text("Build", "**Done** now. Next.", ANNOUNCE_SUMMARY) == (
        "Build replied: Done now. 3 words.")


def test_turn_end_levels():
    assert announce.turn_end_text("QM", IDLE, "", "", ANNOUNCE_FULL) == "QM finished."
    assert announce.turn_end_text("QM", NEEDS_YOU, "Approve it", "Ready? Yes.",
                                  ANNOUNCE_SUMMARY) == "QM needs you: Approve it. Ready?"
    assert announce.turn_end_text("QM", IDLE, "", "All done.", ANNOUNCE_FULL) == \
        "QM finished. All done."
    assert announce.turn_end_text("QM", IDLE, "", "x", ANNOUNCE_SILENT) is None


def test_first_sentence_and_status_text():
    assert announce.first_sentence("No full stop here") == "No full stop here"
    assert announce.first_sentence("a" * 300).endswith("…")
    cut = announce.status_text("x " * 200)
    assert len(cut) <= 150 and cut.endswith("x…")
    assert announce.status_text("x" * 150) == "x" * 150  # fits: as it is


def test_the_status_bar_cuts_at_a_word():
    """0.6.7 bld01's acceptance test: "a test covers a slow se." Cut at a
    word, with "…", and nothing else changed (batch 1: __init__.py kept)."""
    text = "Fixed __init__.py. " + "A test covers a slow server " * 10
    cut = announce.status_text(text)
    assert cut.startswith("Fixed __init__.py.") and cut.endswith("…")
    assert cut[:-1].rsplit(" ", 1)[1] in {"A", "test", "covers", "a", "slow", "server"}


def test_a_reply_cut_for_the_status_bar_ends_with_an_ellipsis_not_a_full_stop():
    """0.6.7 bld12's acceptance test read "…A test covers a slow." in the
    status bar, which sounds like the end of the reply. The app's text ended
    "slow…": the test's log is plain ASCII, where "…" came out as "." (its
    "Loading messages…" is "Loading messages." too). Pinned with that reply,
    and that speech is given the "…" as it is."""
    from thechatplace.speech import strip_for_speech
    said = announce.reply_text(
        "Shopping list", "## The fix\n\nThe timer now starts in `on_connect`, after the socket "
        "opens. It starts after the socket opens. A test covers a slow server.\n\n"
        "```python\ndef on_connect(self):\n    self.timer.start()\n    return True\n```\n",
        ANNOUNCE_FULL)
    assert said.endswith("A test covers a slow server. Code block, Python, 3 lines.")
    cut = announce.status_text(said)
    assert cut.endswith("A test covers a slow…") and len(cut) <= 150
    assert strip_for_speech(cut) == cut
    assert announce.status_text(said[:150]) == said[:150]  # not cut: its own ending
    # Joined to a sentence after it, a cut text keeps the "…" and gets no full stop.
    from thechatplace.ui_text import end_sentence
    assert end_sentence(cut) == cut


def test_a_reply_says_its_list_items_as_the_messages_list_does():
    """0.6.7 bld01: the status bar kept each list item's "-" ("Summary. - First
    point: …"); the messages list says them as sentences, without it."""
    reply = ("## Summary\n\nThe retry timer now starts in `on_connect`.\n\n"
             "- First point: the socket opens first.\n- Second point: a **slow** server.\n")
    full = announce.reply_text("Count test", reply, ANNOUNCE_FULL)
    assert full == ("Count test replied. Summary. The retry timer now starts in on_connect. "
                    "First point: the socket opens first. Second point: a slow server.")
    assert full.split("replied. ", 1)[1] == announce.spoken_markdown(reply, describe_code=True)
    assert announce.reply_sentence(reply) == "Summary. The retry timer now starts in on_connect."
    listed = "- First point: the socket opens first.\n- Second point."
    assert announce.reply_sentence(listed) == "First point: the socket opens first."
    summary = announce.reply_text("Count test", listed, ANNOUNCE_SUMMARY)
    assert summary.startswith("Count test replied: First point: the socket opens first.")
    assert "-" not in summary
    # A code block is what it is, as in the list, in the whole reply; its
    # first sentence keeps the short note.
    coded = "Run this:\n\n```python\nprint(1)\n```\n"
    assert "Code block, Python, 1 line" in announce.reply_text("QM", coded, ANNOUNCE_FULL)
    assert announce.reply_sentence("```python\nprint(1)\n```") == "Code block omitted."


def test_own_message_read_back_follows_the_level_and_setting():
    message = "Fix the build.  Then run\nthe tests"
    # Which session comes first, so it's heard even if the rest is cut off.
    assert announce.sent_text("QM", message, ANNOUNCE_FULL, True) == \
        "Sent to QM: Fix the build. Then run the tests."
    assert announce.sent_text("QM", message, ANNOUNCE_SUMMARY, True) == \
        "Sent to QM: Fix the build."
    assert announce.sent_text("QM", message, ANNOUNCE_FULL, False) == "Sent. QM is working."
    assert announce.sent_text("QM", message, ANNOUNCE_SILENT, True) == "Sent. QM is working."
    assert announce.sent_text("QM", "Is it done?", ANNOUNCE_FULL, True) == \
        "Sent to QM: Is it done?"
    assert announce.sent_text("QM", "x", ANNOUNCE_FULL, True, queued=True) == \
        "Sent your queued message. QM is working."
    assert announce.queued_text("QM", "and the docs", ANNOUNCE_FULL, True) == \
        "Queued for QM: and the docs."
    assert announce.queued_text("QM", "more", ANNOUNCE_FULL, True, added=True) == \
        "Also queued for QM: more."
    assert announce.queued_text("QM", "more", ANNOUNCE_FULL, False) == \
        "Queued. It will be sent when QM finishes."


def spoken(text):
    """What the speaker actually says: the engine gets strip_for_speech's output."""
    return strip_for_speech(text)


def test_own_message_markdown_is_read_as_words():
    fenced = "Look at this:\n```python\nx = 1. y = 2\n```"
    assert spoken(announce.sent_text("QM", fenced, ANNOUNCE_SUMMARY, True)) == \
        "Sent to QM: Look at this."
    assert spoken(announce.sent_text("QM", fenced, ANNOUNCE_FULL, True)) == \
        "Sent to QM: Look at this. Code block omitted."
    plan = "Plan\n## Steps\n- do **this**\n- then that\n1. last"
    assert spoken(announce.sent_text("QM", plan, ANNOUNCE_FULL, True)) == \
        "Sent to QM: Plan. Steps. do this. then that. last."
    assert spoken(announce.sent_text("QM", "```\nonly code\n```", ANNOUNCE_FULL, True)) == \
        "Sent to QM: Code block omitted."
    assert announce.sent_text("QM", "```\n```", ANNOUNCE_FULL, True) == \
        "Sent to QM: Code block omitted."
    assert announce.sent_text("QM", "  \n ", ANNOUNCE_FULL, True) == "Sent. QM is working."


def test_long_own_message_is_capped_at_the_full_level():
    text = announce.sent_text("QM", "word " * 120, ANNOUNCE_FULL, True)
    assert len(text) < announce.OWN_LIMIT + 60
    assert text.endswith("word… and 60 more words.")
    # 301 characters: everything but the last word fits.
    assert announce.sent_text("QM", "a " * 150 + "b", ANNOUNCE_FULL, True).endswith(
        "… and 1 more word.")
    short = "x" * announce.OWN_LIMIT
    assert announce.sent_text("QM", short, ANNOUNCE_FULL, True) == f"Sent to QM: {short}."
    # One word longer than the limit is still cut.
    url = "https://example.com/" + "x" * 400
    assert announce.sent_text("QM", url, ANNOUNCE_FULL, True) == \
        f"Sent to QM: {url[:announce.OWN_LIMIT]}…"


def test_speech_settings_defaults_and_round_trip(tmp_path):
    path = tmp_path / "speech.json"
    settings = SpeechSettings.load(path)
    assert settings.announce == ANNOUNCE_FULL and settings.enabled
    assert settings.announce_all_sessions
    assert settings.announce_own  # on unless Kelly turns it off
    settings.announce = ANNOUNCE_SILENT
    settings.announce_all_sessions = False
    settings.announce_own = False
    settings.save(path)
    again = SpeechSettings.load(path)
    assert again.announce == ANNOUNCE_SILENT and not again.enabled
    assert not again.announce_all_sessions
    assert not again.announce_own


def test_the_ungrouped_view_is_remembered(tmp_path):
    path = tmp_path / "speech.json"
    settings = SpeechSettings.load(path)
    settings.session_view = "ungrouped"
    settings.save(path)
    assert SpeechSettings.load(path).session_view == "ungrouped"
    assert "enabled" not in json.loads(path.read_text())


def test_claude_in_chrome_follows_the_extension_until_chosen(tmp_path, monkeypatch):
    # #319: unset, Claude chats get Chrome only where Claude Code has found
    # the extension; a choice in Settings is kept either way.
    from thechatplace import platform_paths
    installed = {"yes": True}
    monkeypatch.setattr(platform_paths, "claude_chrome_extension_installed",
                        lambda: installed["yes"])
    path = tmp_path / "speech.json"
    settings = SpeechSettings.load(path)
    assert settings.claude_in_chrome is None and settings.chrome_on()
    installed["yes"] = False
    assert not settings.chrome_on()
    settings.claude_in_chrome = True
    settings.save(path)
    assert SpeechSettings.load(path).chrome_on()
    settings.claude_in_chrome = False
    settings.save(path)
    installed["yes"] = True
    assert not SpeechSettings.load(path).chrome_on()
    path.write_text(json.dumps({"claude_in_chrome": "on"}), encoding="utf-8")
    assert SpeechSettings.load(path).claude_in_chrome is None


def test_speech_settings_bad_values(tmp_path):
    path = tmp_path / "speech.json"
    path.write_text(json.dumps({"announce": "shout", "rate_preset": "warp"}))
    settings = SpeechSettings.load(path)
    assert settings.announce == ANNOUNCE_FULL and settings.rate_preset == "default"
    path.write_text("garbage")
    assert SpeechSettings.load(path).announce == ANNOUNCE_FULL


def test_shortcut_list_has_the_essentials():
    text = shortcuts_text(platform="win32")
    for needle in ("Enter", "Ctrl+O", "Ctrl+N", "F5", "Escape", "Ctrl+Enter", "F1", "Ctrl+T"):
        assert needle in text


@pytest.mark.parametrize("message, level, heard", [
    # Abbreviations and initials don't end the first sentence.
    ("Use e.g. the docs. Then go", ANNOUNCE_SUMMARY, "Use e.g. the docs."),
    ("Dr. Smith said hi. Then left", ANNOUNCE_SUMMARY, "Dr. Smith said hi."),
    ("J. Smith wrote it. Read it", ANNOUNCE_SUMMARY, "J. Smith wrote it."),
    # Wrapped prose reads on, whatever the next line starts with.
    ("When the build is done\nI want you to run the tests\nQuickMail first", ANNOUNCE_FULL,
     "When the build is done I want you to run the tests QuickMail first."),
    ("Call me at\n555-1234", ANNOUNCE_FULL, "Call me at 555-1234."),
    ("Mr. Smith\nwent home", ANNOUNCE_SUMMARY, "Mr. Smith went home."),
    # Blank lines, headings, list items, quotes and rules end a sentence.
    ("First paragraph here\n\nSecond paragraph", ANNOUNCE_FULL,
     "First paragraph here. Second paragraph."),
    ("> I said this\nI disagree", ANNOUNCE_FULL, "I said this. I disagree."),
    ("> line one\n> line two\nMy answer", ANNOUNCE_FULL, "line one line two. My answer."),
    ("text\n---\nmore", ANNOUNCE_FULL, "text. more."),
    ("- [ ] task one\n- [x] task two", ANNOUNCE_FULL, "task one. task two."),
    ("1. first\n2. second", ANNOUNCE_FULL, "first. second."),
    # A year or a big number isn't a list marker.
    ("2026. That was the year.", ANNOUNCE_FULL, "2026. That was the year."),
    ("100) things", ANNOUNCE_FULL, "100) things."),
    # An unclosed fence is still a code block.
    ("Unclosed fence\n```\ncode here\nmore code", ANNOUNCE_FULL,
     "Unclosed fence. Code block omitted."),
    # Emphasis across a line break, and Windows line endings.
    ("**a\nb**", ANNOUNCE_FULL, "a b."),
    ("Fix it.\r\nThen test.", ANNOUNCE_FULL, "Fix it. Then test."),
])
def test_own_message_reads_as_written(message, level, heard):
    assert spoken(announce.sent_text("QM", message, level, True)) == f"Sent to QM: {heard}"


@pytest.mark.parametrize("message", ["- ", "- \n- \n- ", "- -", "*", "***", "_", "1. ",
                                     "1.\n2.\n3.", "", "  \n\t "])
def test_marks_alone_are_not_read_back(message):
    assert announce.sent_text("QM", message, ANNOUNCE_FULL, True) == "Sent. QM is working."


def test_cap_counts_words_and_code_blocks_separately():
    text = announce.sent_text("QM", "word " * 60 + "\n```\nx\n```", ANNOUNCE_FULL, True)
    assert text.endswith("word… and 1 more word and a code block.")
    two = "word " * 70 + "\n```\nx\n```\n```\ny\n```"
    assert announce.sent_text("QM", two, ANNOUNCE_FULL, True).endswith(
        "… and 10 more words and 2 code blocks.")


def test_summary_cut_is_on_a_word_boundary():
    text = announce.first_sentence("word, " * 60)
    assert text.endswith("word…") and len(text) <= 201


def test_replies_lose_quote_markers_rules_and_unclosed_fences():
    assert strip_for_speech("> quoted\n\n---\n\nAfter") == "quoted\n\n\n\nAfter"
    assert strip_for_speech("Here:\n```\nhalf a snippet") == "Here:\n Code block omitted."
    assert strip_for_speech("***bold***") == "bold"  # emphasis, not a rule


@pytest.mark.parametrize("items,level,said", [
    ([("text", "Let me check the **build**."), ("tool", "Bash: git status"),
      ("tool", "Read: main.py")], "full",
     "Let me check the build. Using Bash: git status; Read: main.py."),
    ([("tool", "Read: a"), ("tool", "Read: b"), ("tool", "Read: c"), ("tool", "Read: d"),
      ("tool", "Bash: x")], "full", "Using Read 4 times, then Bash."),
    ([("tool", "Bash: git status")], "summary", "Using Bash."),
    ([("text", "One. Two."), ("tool", "Edit: a.py")], "summary", "One. Using Edit."),
    ([("tool", "Bash: x")], "silent", None),
    ([], "full", None),
    ([("text", "```\ncode only\n```")], "full", "Code block omitted."),
])
def test_activity_text(items, level, said):
    from thechatplace.announce import activity_text
    assert activity_text(items, level) == said


def test_activity_text_cuts_long_details():
    from thechatplace.announce import activity_text
    said = activity_text([("tool", "Bash: " + "word " * 60)], "full")
    assert said.endswith("…") and len(said) < 140


@pytest.mark.parametrize("items,level,said", [
    ([("tool", "Read: a"), ("tool", "Bash: b"), ("tool", "Read: c"), ("tool", "Bash: d")],
     "full", "Using Read twice and Bash twice."),
    ([("tool", "Read: a"), ("tool", "Read: b")], "summary", "Using Read twice."),
    ([("tool", "mcp__github__create_issue: Fix it")], "full", "Using github create issue: Fix it."),
    ([("tool", "mcp__github__create_issue: Fix it")], "summary", "Using github create issue."),
])
def test_activity_text_counts_and_names(items, level, said):
    from thechatplace.announce import activity_text
    assert activity_text(items, level) == said
def test_spoken_markdown_reads_a_whole_message():
    from thechatplace.announce import spoken_markdown
    assert spoken_markdown("## Summary\nThe build **passes**.\n\n- one\n- two\n\n```py\nx=1\n```\nDone") == (
        "Summary. The build passes. one. two. Code block omitted. Done.")
    assert spoken_markdown("") == "" and spoken_markdown("```\nonly code\n```") == "Code block omitted."


#: What strip_for_speech's emphasis and link passes replaced (#799).
_OLD_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_OLD_STARS = re.compile(r"(\*{1,3})(\S(?:.*?\S)?)\1")
_OLD_UNDERSCORES = re.compile(r"(?<!\w)(_{1,3})(\S(?:.*?\S)?)\1(?!\w)")


def test_marks_are_dropped_as_the_patterns_they_replaced_did():
    from thechatplace.speech import _without_emphasis, _without_links
    random = Random(799)
    for _ in range(20_000):
        text = "".join(random.choice("**__ab \n[]()é\t") for _ in range(random.randrange(24)))
        assert _without_emphasis(text, "*") == _OLD_STARS.sub(r"\2", text), repr(text)
        assert _without_emphasis(text, "_") == _OLD_UNDERSCORES.sub(r"\2", text), repr(text)
        assert _without_links(text) == _OLD_LINK.sub(r"\1", text), repr(text)
    from thechatplace.speech import strip_for_speech
    assert strip_for_speech("one\r\ntwo ") == "one\ntwo"  # no marks at all


@pytest.mark.parametrize("piece", ["*a ", "char *name, ", "self._private = _other ", "[a ", "[a](b ",
                                   "**", "_ ", "a_ _b "])
def test_a_long_message_of_marks_with_no_partner_is_quick(piece):
    """#799: 60 KB of "*a " took half a minute, on the window's lock. Every
    chat's messages are put into words as it loads now."""
    from thechatplace.announce import spoken_markdown
    text = piece * (60_000 // len(piece))
    start = time.perf_counter()
    spoken_markdown(text, describe_code=True)
    assert time.perf_counter() - start < 2  # about a tenth of a second on a slow PC


@pytest.mark.parametrize("text, said", [
    ("https://github.com/a/b/issues/3 fails", "https://github.com/a/b/issues/3 fails"),  # whole
    ("```python\nprint(1)\n```\nDone", "Code block, Python, 1 line."),
    ("~~~\na\nb\n~~~", "Code block, 2 lines."),
    ("---\n\nAfter the line", "After the line"),
    ("~~gone~~ stays", "~~gone~~ stays"),
    ("## **Results**\n\nAll passed", "Results."),
    ("## Results:", "Results:"),
    ("- one\n- two", "one"),
    ("Use `pytest` on test_a_b", "Use pytest on test_a_b"),
    ("word " * 100, "word " * 59 + "word…"),
    ("---", ""), ("", ""),
])
def test_a_first_line_loses_only_its_marks(text, said):
    from thechatplace.announce import first_spoken_line
    assert first_spoken_line(text) == said


def test_peer_message_announcement():
    """#123: a message from another session names it; silent says nothing."""
    assert announce.peer_text("Hub", "coordinate", "PR is up. CI running.", ANNOUNCE_FULL) ==         "Hub: message from coordinate. PR is up. CI running."
    assert announce.peer_text("Hub", "coordinate", "PR is up. CI running.",
                              ANNOUNCE_SUMMARY) == "Hub: message from coordinate: PR is up."
    assert announce.peer_text("Hub", "", "hi", ANNOUNCE_FULL) ==         "Hub: message from another session. hi"
    assert announce.peer_text("Hub", "x", "hi", ANNOUNCE_SILENT) is None
    assert announce.peer_text("Hub", "x", "  ", ANNOUNCE_FULL) is None


def test_nvda_is_offered_whenever_it_is_installed():
    """The probe calls NVDA "available" only if it finds a controller client
    of its own, so NVDA vanished from the list on a normal install (#98). The
    app ships the client now, so installed or running is enough."""
    from thechatplace.speech import _parse_windows_probe
    probe = {"screenReaders": [
        {"engine": "jaws", "name": "JAWS", "available": True, "running": True},
        {"engine": "nvda", "name": "NVDA", "available": False, "installed": True,
         "running": False},
    ], "systemVoices": {"engine": "onecore", "displayName": "Microsoft Zira",
                        "match": "MSTTS_V110_enUS_ZiraM"}}
    labels = [o.label for o in _parse_windows_probe(json.dumps(probe))]
    assert labels[1:] == ["JAWS screen reader",
                          "NVDA screen reader (not running right now)",
                          "Microsoft Zira — Windows voice (OneCore)"]
    probe["screenReaders"] = [{"engine": "nvda", "available": False, "installed": False,
                               "running": False}]
    assert [o.engine for o in _parse_windows_probe(json.dumps(probe))] == ["auto", "onecore"]


def test_update_notice_settings_round_trip_and_default(tmp_path):
    # #141: the notice is on unless turned off; the last version run is kept.
    path = tmp_path / "speech.json"
    settings = SpeechSettings.load(path)
    assert settings.update_installed_notice is True
    assert settings.last_run_version == ""
    settings.update_installed_notice = False
    settings.last_run_version = "0.1.4"
    settings.save(path)
    again = SpeechSettings.load(path)
    assert again.update_installed_notice is False
    assert again.last_run_version == "0.1.4"
    assert again.portable_updates == {}
    # Each portable copy's update being applied, under its folder (#747).
    again.portable_updates = {r"D:\Tools\TheChatPlace": "0.1.5"}
    again.save(path)
    assert SpeechSettings.load(path).portable_updates == {r"D:\Tools\TheChatPlace": "0.1.5"}
    path.write_text('{"update_installed_notice": "no", "last_run_version": 7, '
                    '"portable_updates": "0.1.5"}', encoding="utf-8")
    odd = SpeechSettings.load(path)
    assert odd.update_installed_notice is True
    assert odd.last_run_version == ""
    assert odd.portable_updates == {}


def test_startup_update_check_setting_round_trip_and_default(tmp_path):
    # On unless turned off, as 0.4.1 saved it: an absent or odd value means on.
    path = tmp_path / "speech.json"
    assert SpeechSettings.load(path).check_updates_at_start is True
    settings = SpeechSettings.load(path)
    settings.check_updates_at_start = False
    settings.save(path)
    assert json.loads(path.read_text(encoding="utf-8"))["check_updates_at_start"] is False
    assert SpeechSettings.load(path).check_updates_at_start is False
    path.write_text('{"session_order": "name"}', encoding="utf-8")
    assert SpeechSettings.load(path).check_updates_at_start is True
    path.write_text('{"check_updates_at_start": "no"}', encoding="utf-8")
    assert SpeechSettings.load(path).check_updates_at_start is True


def test_saving_keeps_settings_a_newer_release_wrote(tmp_path):
    # 0.6 -> 0.5 -> 0.6 (as 0.4.1 does for 0.5, #611): what a newer release
    # saved must still be there when it starts again, even after this one
    # saved a change. The names stand in for settings this release lacks.
    import dataclasses
    path = tmp_path / "speech.json"
    newer = {"announce": "full", "sounds_on": True, "later_flag": True, "later_volume": 60,
             "later_scheme": "user-1", "later_schemes": {"user-1": {"reply": "a.wav"}}}
    path.write_text(json.dumps(newer), encoding="utf-8")
    settings = SpeechSettings.load(path)
    assert not hasattr(settings, "later_flag")
    # The Settings dialog hands back a copy, not what was loaded.
    changed = dataclasses.replace(settings, check_updates_at_start=False, sounds_on=False)
    changed.save(path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["check_updates_at_start"] is False
    # A known setting is this release's to write, never the file's old value.
    assert saved["sounds_on"] is False
    for name in ("later_flag", "later_volume", "later_scheme", "later_schemes"):
        assert saved[name] == newer[name]
    changed.announce = ANNOUNCE_SUMMARY
    changed.save(path)
    assert json.loads(path.read_text(encoding="utf-8"))["announce"] == changed.announce


def test_saving_over_an_unreadable_settings_file_keeps_nothing_from_it(tmp_path):
    path = tmp_path / "speech.json"
    path.write_text("{not json", encoding="utf-8")
    SpeechSettings().save(path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert set(saved) == {f.name for f in dataclasses_fields(SpeechSettings)}
    path.write_text("[1, 2]", encoding="utf-8")
    SpeechSettings().save(path)
    assert isinstance(json.loads(path.read_text(encoding="utf-8")), dict)


def test_what_is_still_running_in_the_background():
    from thechatplace.announce import background_text
    assert background_text(["Windows build"]) == \
        "Still running in the background: Windows build."
    assert background_text(["Build", " Watch\nCI "]) == \
        "Still running in the background: Build; Watch CI."
    assert background_text([]) == "Still running in the background."
    assert background_text(["", " "]) == "Still running in the background."


@pytest.mark.parametrize("value", [True, False, "true", 1, None])
def test_codex_discovery_preserves_three_states(tmp_path, value):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"codex_enabled": value}))
    settings = SpeechSettings.load(path)
    assert settings.codex_enabled is (value if type(value) is bool else None)
    settings.save(path)
    assert SpeechSettings.load(path).codex_enabled is (value if type(value) is bool else None)


@pytest.mark.parametrize("choice", [None, True, False])
@pytest.mark.parametrize("installed", [False, True])
def test_codex_effective_setting_requires_native_cli(monkeypatch, choice, installed):
    from thechatplace import platform_paths
    monkeypatch.setattr(platform_paths, "find_codex", lambda: "native-codex" if installed else None)
    assert SpeechSettings(codex_enabled=choice).includes_codex() is (installed and choice is not False)


def test_legacy_settings_without_codex_key_are_automatic(tmp_path):
    path = tmp_path / "speech.json"
    path.write_text('{"announce": "full"}')
    assert SpeechSettings.load(path).codex_enabled is None


def test_steer_texts():
    # #238, #239: on its way (Claude), or accepted (Codex); read back per setting.
    assert announce.steered_text("QM", "and the docs", ANNOUNCE_FULL, True) == \
        "Steering QM: and the docs."
    assert announce.steered_text("QM", "and the docs", ANNOUNCE_FULL, False) == \
        "Steering QM. It takes your message at its next step."
    assert announce.steered_text("QM", "and the docs", ANNOUNCE_FULL, True, accepted=True) == \
        "Steered QM: and the docs."
    assert announce.steered_text("QM", "x", ANNOUNCE_SILENT, True, accepted=True) == \
        "Steered QM. It has your message."
    assert announce.steer_taken_text("QM", late=False) == "QM has your message."
    assert announce.steer_taken_text("QM", late=True) == \
        "QM had finished, and is answering your message now."


def test_codex_new_chat_defaults_are_opt_in_and_round_trip(tmp_path):
    from thechatplace.speech import SpeechSettings
    path = tmp_path / "speech.json"
    path.write_text('{"codex_read_only": "false", "codex_remember_model": 1, "codex_last_model": "old"}')
    settings = SpeechSettings.load(path)
    assert not settings.codex_read_only and not settings.codex_remember_model
    assert not settings.codex_last_model
    settings.codex_read_only = settings.codex_remember_model = True
    settings.codex_last_model, settings.codex_last_effort = "test-model", "high"
    settings.save(path)
    saved = SpeechSettings.load(path)
    assert saved.codex_read_only and saved.codex_remember_model
    assert (saved.codex_last_model, saved.codex_last_effort) == ("test-model", "high")
