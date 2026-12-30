"""How a row is laid out for the eye (row_look) holds the very words its text
says, and the colours it's drawn in (ui/row_drawing) can be read. No window."""
import pytest

from test_visual_style import contrast
from thechatplace import express, row_look
from thechatplace.message_columns import DEFAULT_MESSAGE_FIELDS, MESSAGE_FIELD_IDS, join_row
from thechatplace.sessions import (DEFAULT_FIELDS, EXPRESS_FIELD_IDS, FIELD_IDS, IDLE, NEEDS_YOU, OWN,
                                   WORKING, SessionInfo)
from thechatplace.transcript import ASSISTANT, QUEUED, THINKING, TOPIC, USER, ChatMessage

NOW = 1_800_000_000_000


def session(**more):
    given = dict(source=OWN, key="s", cli_session_id="s", title="Release notes, final",
                 cwd="C:\\x\\AIChat", last_activity_ms=NOW - 240_000, state=IDLE)
    given.update(more)
    return SessionInfo(**given)


@pytest.mark.parametrize("fields", [DEFAULT_FIELDS, FIELD_IDS, list(reversed(FIELD_IDS)),
                                    ["status", "folder"], ["hidden"]],
                         ids=["default", "all", "reversed", "no title", "nothing to say"])
@pytest.mark.parametrize("more", [{}, {"state": NEEDS_YOU, "detail": "allow a command"},
                                  {"state": WORKING, "unread": True, "favorite": True,
                                   "last_message": "Claude: Done, all of it."}],
                         ids=["idle", "needs you", "working"])
def test_a_chat_is_drawn_with_the_words_its_row_reads(fields, more):
    info = session(**more)
    parts = info.list_parts(NOW, fields)
    assert info.list_line(NOW, fields) == ", ".join(text for _f, text in parts)
    look = row_look.chat(parts)
    assert sorted(row_look.words(look)) == sorted(text for _f, text in parts)
    assert look.title


def test_what_needs_you_comes_first_and_what_most_rows_share_last():
    info = session(state=NEEDS_YOU, detail="allow a command", unread=True)
    look = row_look.chat(info.list_parts(NOW, DEFAULT_FIELDS))
    assert look.title == "Release notes, final"
    assert look.details[0] == ("needs you: allow a command", row_look.ALERT)
    assert look.details[1] == ("new reply", row_look.NEWS)
    look = row_look.chat(session().list_parts(NOW, DEFAULT_FIELDS))
    said = [text for text, _tone in look.details]
    assert said.index("idle") > said.index(next(t for t in said if t.startswith("active")))


def test_the_express_row_is_drawn_as_a_chat_with_its_own_words():
    rows = [session(state=NEEDS_YOU), session(state=WORKING, unread=True)]
    row = express.ExpressRow(express.summary(rows))
    look = row_look.chat(row.list_parts())
    assert look.title == "Express"
    assert ", ".join(row_look.words(look)) == row.list_line()


@pytest.mark.parametrize("whole", [True, False])
def test_an_express_row_gives_its_newest_line_a_line_of_its_own(whole):
    info = session(last_message="Claude: Done.", last_reply="Done.")
    parts = express.row_parts(info, EXPRESS_FIELD_IDS, NOW, whole)
    assert express.row_text(info, EXPRESS_FIELD_IDS, NOW, whole) == ", ".join(t for _f, t in parts)
    look = row_look.chat(parts, lines=3)
    assert look.body == "Claude: Done.  Done."
    assert all("Done" not in text for text, _tone in look.details)


@pytest.mark.parametrize("fields", [DEFAULT_MESSAGE_FIELDS, MESSAGE_FIELD_IDS, ["message"]])
def test_a_message_is_drawn_with_the_words_its_row_reads(fields):
    said = ChatMessage(ASSISTANT, "Done.", key="k")
    parts = {"speaker": "Claude", "message": "Done.", "cost": "Cost: 19 cents",
             "favorite": "Favorite", "time": "3:42 PM"}
    look = row_look.message(said, parts, fields)
    text = join_row(parts, fields)
    assert all(piece in text for piece in row_look.words(look))
    assert len(row_look.words(look)) == len(fields)
    assert look.body == "Done."


def test_yours_replies_activity_and_topics_are_told_apart():
    kinds = {kind: row_look.message(ChatMessage(kind, "x", key="k"), {"message": "x"},
                                    ["message"]).kind
             for kind in (USER, QUEUED, ASSISTANT, THINKING, TOPIC)}
    assert kinds == {USER: row_look.YOURS, QUEUED: row_look.YOURS, ASSISTANT: row_look.AI,
                     THINKING: row_look.QUIET, TOPIC: row_look.DIVIDER}


def test_the_rows_colours_can_be_read():
    pytest.importorskip("wx")
    from thechatplace.ui import row_drawing as d

    def hexed(colour):
        return "#%02x%02x%02x" % colour
    white = (255, 255, 255)
    for back in (white, d.YOURS_BACK, d.DIVIDER_BACK, d.CHOSEN_BACK):
        for words in (d.INK, d.SOFT, d.ACCENT, d.ALERT):
            assert contrast(hexed(words), hexed(back)) >= 4.5, (words, back)
    # The bar marks your row in the list without the focus (#181).
    assert contrast(hexed(d.CHOSEN_BAR), hexed(d.CHOSEN_BACK)) >= 3
