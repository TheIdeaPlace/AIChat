"""View, Message List Columns: what each message's row reads, and in what order.
Windowless."""
import json

import pytest
from datetime import datetime, timedelta, timezone

from thechatplace.message_columns import (DEFAULT_MESSAGE_FIELDS, MESSAGE_FIELD_COST,
                                          MESSAGE_FIELD_SPEAKER, MESSAGE_FIELD_TEXT,
                                          MESSAGE_FIELD_TIME, MESSAGE_FIELD_IDS,
                                          clean_message_fields, join_row, spoken_time)
from thechatplace.speech import SpeechSettings

PARTS = {MESSAGE_FIELD_SPEAKER: "Claude", MESSAGE_FIELD_TEXT: "Done. The tests pass.",
         MESSAGE_FIELD_COST: "Cost: 19 cents", MESSAGE_FIELD_TIME: "3:42 PM"}


def test_the_default_reads_as_rows_always_did():
    assert join_row(PARTS, DEFAULT_MESSAGE_FIELDS) == (
        "Claude: Done. The tests pass. Cost: 19 cents")
    # No full stop after a colon, a question or an ellipsis; one after a bare end.
    assert join_row({**PARTS, MESSAGE_FIELD_TEXT: "Here's the list:"},
                    DEFAULT_MESSAGE_FIELDS) == "Claude: Here's the list: Cost: 19 cents"
    assert join_row({**PARTS, MESSAGE_FIELD_TEXT: "Ready?"},
                    DEFAULT_MESSAGE_FIELDS) == "Claude: Ready? Cost: 19 cents"
    assert join_row({**PARTS, MESSAGE_FIELD_TEXT: "No stop"},
                    DEFAULT_MESSAGE_FIELDS) == "Claude: No stop. Cost: 19 cents"


def test_who_can_go():
    assert join_row(PARTS, [MESSAGE_FIELD_TEXT, MESSAGE_FIELD_COST]) == (
        "Done. The tests pass. Cost: 19 cents")


def test_cost_can_come_first():
    assert join_row(PARTS, [MESSAGE_FIELD_COST, MESSAGE_FIELD_SPEAKER, MESSAGE_FIELD_TEXT]) == (
        "Cost: 19 cents. Claude: Done. The tests pass.")
    assert join_row(PARTS, [MESSAGE_FIELD_COST, MESSAGE_FIELD_TEXT]) == (
        "Cost: 19 cents. Done. The tests pass.")


def test_parts_with_nothing_to_say_are_left_out():
    """Your own messages have no cost; a subscription chat's replies neither."""
    mine = {MESSAGE_FIELD_SPEAKER: "You", MESSAGE_FIELD_TEXT: "Run the tests.",
            MESSAGE_FIELD_COST: "", MESSAGE_FIELD_TIME: ""}
    assert join_row(mine, [MESSAGE_FIELD_COST, MESSAGE_FIELD_TIME, MESSAGE_FIELD_SPEAKER,
                           MESSAGE_FIELD_TEXT]) == "You: Run the tests."


def test_who_last_has_no_colon():
    assert join_row(PARTS, [MESSAGE_FIELD_TEXT, MESSAGE_FIELD_SPEAKER]) == (
        "Done. The tests pass. Claude")


def test_time_where_it_is_put():
    assert join_row(PARTS, [MESSAGE_FIELD_TIME, MESSAGE_FIELD_SPEAKER, MESSAGE_FIELD_TEXT]) == (
        "3:42 PM. Claude: Done. The tests pass.")
    assert join_row(PARTS, [MESSAGE_FIELD_SPEAKER, MESSAGE_FIELD_TEXT, MESSAGE_FIELD_TIME]) == (
        "Claude: Done. The tests pass. 3:42 PM")


def test_spoken_time_is_a_clock_time_with_the_day_when_not_today():
    # Naive local times made aware one by one, so each has its own day's
    # offset (daylight saving time differs between today and 40 days ago).
    def at(day, hour=15):
        return datetime(day.year, day.month, day.day, hour, 4).astimezone()
    today = at(datetime.now())
    assert spoken_time(today.isoformat(), now=today) == "3:04 PM"
    assert spoken_time(at(today, 0).isoformat(), now=today) == "12:04 AM"
    assert spoken_time(at(today, 12).isoformat(), now=today) == "12:04 PM"
    earlier = at(today - timedelta(days=40))
    expected_day = f"{'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[earlier.month - 1]} {earlier.day}"
    said = spoken_time(earlier.isoformat(), now=today)
    if earlier.year == today.year:
        assert said == f"{expected_day}, 3:04 PM"
    else:
        assert said == f"{expected_day}, {earlier.year}, 3:04 PM"
    long_ago = at(datetime(today.year - 2, 6, 1))
    assert spoken_time(long_ago.isoformat(), now=today).endswith(f", {long_ago.year}, 3:04 PM")


def test_spoken_time_reads_utc_stamps_as_transcripts_write_them():
    moment = datetime(2026, 12, 3, 20, 15, tzinfo=timezone.utc)
    stamp = "2026-12-03T20:15:00.000Z"
    local = moment.astimezone()
    said = spoken_time(stamp, now=local)
    hour = local.hour % 12 or 12
    assert said == f"{hour}:15 {'AM' if local.hour < 12 else 'PM'}"


def test_spoken_time_says_nothing_for_no_time():
    for bad in ("", "not a time", None, 12, "0001-01-01T00:00:00Z", "1969-12-31T23:00:00Z",
                "9999-12-31T23:59:59Z"):
        assert spoken_time(bad) == ""


def test_clean_keeps_known_ids_in_order_and_the_message_always():
    assert clean_message_fields([MESSAGE_FIELD_COST, MESSAGE_FIELD_TEXT]) == [
        MESSAGE_FIELD_COST, MESSAGE_FIELD_TEXT]
    assert clean_message_fields(["newer", MESSAGE_FIELD_COST, MESSAGE_FIELD_COST]) == [
        MESSAGE_FIELD_COST, MESSAGE_FIELD_TEXT]
    assert clean_message_fields([]) == DEFAULT_MESSAGE_FIELDS
    assert clean_message_fields("speaker") == DEFAULT_MESSAGE_FIELDS
    assert clean_message_fields(None) == DEFAULT_MESSAGE_FIELDS
    assert set(DEFAULT_MESSAGE_FIELDS) < set(MESSAGE_FIELD_IDS)


def test_settings_keep_the_choice(tmp_path):
    path = tmp_path / "settings.json"
    settings = SpeechSettings()
    assert settings.message_fields == DEFAULT_MESSAGE_FIELDS
    settings.message_fields = [MESSAGE_FIELD_COST, MESSAGE_FIELD_TEXT]
    settings.save(path)
    assert json.loads(path.read_text(encoding="utf-8"))["message_fields"] == [
        MESSAGE_FIELD_COST, MESSAGE_FIELD_TEXT]
    assert SpeechSettings.load(path).message_fields == [MESSAGE_FIELD_COST, MESSAGE_FIELD_TEXT]


def test_older_settings_read_the_default(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"session_fields": ["title"]}), encoding="utf-8")
    assert SpeechSettings.load(path).message_fields == DEFAULT_MESSAGE_FIELDS


@pytest.mark.parametrize("stamp", ["1970-01-01T00:00:00Z", "2026-12-03", "2026-12-03T",
                                   "1969-12-31T23:59:59Z"])
def test_zero_and_date_only_stamps_say_no_time(stamp):
    assert spoken_time(stamp) == ""


def test_a_stamp_without_a_zone_is_utc():
    with_zone = spoken_time("2026-12-03T20:15:00Z")
    assert spoken_time("2026-12-03T20:15:00") == with_zone
    assert spoken_time("2026-12-03 20:15:00") == with_zone


def _old_row(message, text):
    """The row as it was built before #845: the label, a colon, the text, and
    a reply's cost last."""
    said = f"{message.label}: {text}"
    if not message.cost:
        return said
    said = said.rstrip()
    return f"{said}{'' if said.endswith(('.', '!', '?', '…', ':')) else '.'} {message.cost}"


@pytest.mark.parametrize("kind", ["user", "assistant", "tool", "tool_result", "error",
                                  "queued", "steering", "peer", "plan", "question",
                                  "compaction", "command_output", "command_error",
                                  "permission_notice"])
@pytest.mark.parametrize("text", ["Done.", "Done", "Wait:", "Why?", "More…", "## Heading",
                                  "a" * 300, "  spaced  "])
@pytest.mark.parametrize("cost", ["", "Cost: 19 cents"])
def test_the_default_columns_read_every_row_as_before(kind, text, cost):
    from thechatplace import transcript
    from thechatplace.ui.message_rows import row_text
    message = transcript.ChatMessage(getattr(transcript, kind.upper(), kind), text, key="k",
                                     cost=cost)
    first = text.strip()
    assert row_text(message, first, DEFAULT_MESSAGE_FIELDS) == _old_row(message, first)
