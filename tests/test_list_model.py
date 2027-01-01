"""The list control's plans, with no window: what changes and where the
focus lands, for every scenario the contract names."""
import pytest

from thechatplace.list_model import FIRST, LAST, Landing, Row, plan


def rows(*keys, text="{}"):
    return [Row(k, text.format(k)) for k in keys]


def test_nothing_changed_is_nothing():
    old = rows("a", "b", "c")
    p = plan(old, list(old), "b")
    assert p.kind == "same" and p.focus == 1 and not p.focus_moved_key


def test_first_fill_lands_where_asked():
    p = plan([], rows("a", "b", "c"), None, Landing(LAST))
    assert p.kind == "fill" and p.focus == 2 and p.focus_key == "c"
    p = plan(rows("x"), rows("a", "b"), "x", Landing(FIRST), was_empty=True)
    assert p.kind == "fill" and p.focus == 0


def test_rows_added_above_keep_you_on_your_row():
    p = plan(rows("a", "b", "c"), rows("n1", "n2", "a", "b", "c"), "b")
    assert p.kind == "edit" and p.inserted == [0, 1] and p.removed == []
    assert p.focus == 3 and p.focus_key == "b"
    assert p.focus_renumbered and not p.focus_moved_key and not p.focused_row_changed


def test_a_row_gone_above_keeps_you_on_your_row():
    p = plan(rows("a", "b", "c", "d"), rows("b", "c", "d"), "c")
    assert p.removed == [0] and p.focus == 1 and p.focus_key == "c" and p.focus_renumbered


def test_rows_below_change_nothing_for_you():
    p = plan(rows("a", "b", "c"), rows("a", "b", "x"), "a")
    assert p.kind == "edit" and p.removed == [2] and p.inserted == [2]
    assert p.focus == 0 and not p.focus_renumbered


def test_your_row_gone_lands_on_the_next_then_the_one_before():
    p = plan(rows("a", "b", "c"), rows("a", "c"), "b")
    assert p.focus_key == "c" and p.focus_moved_key
    p = plan(rows("a", "b", "c"), rows("a", "b"), "c")
    assert p.focus_key == "b"
    p = plan(rows("a", "b"), [], "a")
    assert p.focus is None


def test_your_row_changed_is_marked():
    old = rows("a", "b")
    new = [Row("a", "a"), Row("b", "b, working")]
    p = plan(old, new, "b")
    assert p.changed == [1] and p.focused_row_changed and not p.focus_renumbered


def test_a_sort_is_a_reorder_with_your_key_kept():
    p = plan(rows("a", "b", "c", "d"), rows("d", "c", "b", "a"), "b")
    assert p.kind == "reorder" and p.focus == 2 and p.focus_key == "b" and p.focus_renumbered


def test_a_filter_keeps_your_row_if_it_stays():
    p = plan(rows("a", "b", "c", "d"), rows("b", "d"), "d")
    assert p.kind == "edit" and p.focus == 1 and not p.focus_moved_key
    p = plan(rows("a", "b", "c", "d"), rows("b", "d"), "c")
    assert p.focus_key == "d" and p.focus_moved_key


def test_landing_on_a_key():
    p = plan(rows("a", "b"), rows("a", "b"), "a", Landing.on("b"))
    assert p.focus == 1 and p.focus_moved_key and p.kind == "edit"


def test_keys_are_unique():
    with pytest.raises(ValueError):
        plan([], [Row("a", "x"), Row("a", "y")])


@pytest.mark.parametrize("seed", range(40))
def test_any_edit_applied_in_plan_order_gives_the_new_rows(seed):
    """What every backing does with a plan (removed from the bottom up, then
    inserted in order) gives exactly the new rows, for random edits."""
    import random
    rng = random.Random(seed)
    old_keys = [f"k{i}" for i in range(rng.randint(0, 12))]
    survivors = [k for k in old_keys if rng.random() > 0.3]
    new_keys = list(survivors)
    for n in range(rng.randint(0, 4)):
        new_keys.insert(rng.randint(0, len(new_keys)), f"n{seed}-{n}")
    old = rows(*old_keys)
    new = [Row(k, k + ("!" if rng.random() > 0.7 else "")) for k in new_keys]
    focused = rng.choice(old_keys) if old_keys else None
    p = plan(old, new, focused)
    if p.kind in ("fill", "same"):
        return
    working = list(old)
    for i in sorted(p.removed, reverse=True):
        del working[i]
    for i in p.inserted:
        working.insert(i, p.rows[i])
    assert [r.key for r in working] == new_keys
    for i in p.changed:
        working[i] = p.rows[i]
    assert working == new


def test_unique_keys_keeps_repeats_apart():
    from thechatplace.list_model import unique_keys
    assert unique_keys(["a", "b", "a", "a"]) == ["a", "b", ("a", 1), ("a", 2)]
