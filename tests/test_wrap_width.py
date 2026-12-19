"""Wrapping a heading to a width, long words included (#701).

wx's own Wrap breaks only at spaces, so a tool's name such as
synthetic_server__write_a_file ran off a narrow dialog. ui_text.wrap_to_width
breaks at spaces, then a word too long for a line after an underscore,
hyphen, dot or slash, then between letters. Measured here by characters;
the dialog measures in pixels with its own font.
"""
import pytest

from thechatplace.ui_text import wrap_to_width


def lines(text, width):
    return wrap_to_width(text, width, len).split("\n")


def test_short_words_wrap_at_spaces():
    assert lines("Muse Code wants to write a file", 16) == ["Muse Code wants", "to write a file"]


def test_text_that_fits_is_left_as_it_is():
    assert wrap_to_width("Muse Code asks", 40, len) == "Muse Code asks"


def test_a_long_tool_name_breaks_after_its_underscores():
    got = lines("using synthetic_server__write_a_file_into_the_workspace", 20)
    assert all(len(line) <= 20 for line in got)
    assert got[0] == "using"
    # Broken only after an underscore: every line but the last ends with one.
    assert all(line.endswith("_") for line in got[1:-1])
    assert "".join(got[1:]) == "synthetic_server__write_a_file_into_the_workspace"


@pytest.mark.parametrize("mark", ["-", ".", "/"])
def test_other_natural_breaks(mark):
    word = mark.join(["segment"] * 6)
    got = lines(word, 18)
    assert all(len(line) <= 18 for line in got) and "".join(got) == word
    assert all(line.endswith(mark) for line in got[:-1])


def test_a_word_with_nowhere_to_break_is_broken_between_letters():
    assert lines("abcdefghij", 4) == ["abcd", "efgh", "ij"]


def test_nothing_is_lost_or_added():
    text = ("Muse Code wants to write a file, using "
            "synthetic_server__write_a_file_into_the_workspace_with_a_long_name&more:")
    for width in (10, 25, 40, 200):
        got = lines(text, width)
        assert all(len(line) <= width for line in got)
        assert "".join(got).replace(" ", "") == text.replace(" ", "")


def test_a_long_word_takes_few_measurements():
    """The heading rewraps on every size change as the dialog is dragged:
    finding where a long word breaks halves the range rather than trying
    one letter more at a time (#701)."""
    measured = []

    def measure(part):
        measured.append(part)
        return len(part)
    word = "synthetic_server__write_a_file_into_the_workspace_with_a_long_name" * 2
    wrap_to_width("using " + word, 20, measure)
    lines = len(wrap_to_width("using " + word, 20, len).split("\n"))
    # About log2(20) a line, and a few more each: not a letter at a time.
    assert len(measured) <= lines * 12


def test_a_width_too_small_for_one_character_still_ends():
    assert lines("abc", 0) == ["a", "b", "c"]
