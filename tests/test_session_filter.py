"""View, Filter Sessions (#548): the model, without wx."""
import pytest

from thechatplace import announce, session_filter as sf
from thechatplace.sessions import (DESKTOP, IDLE, KEPT, NEEDS_YOU, OWN, STATUS_UNAVAILABLE,
                                   TERMINAL, WORKING, SessionInfo)


def _info(key, state=IDLE, source=DESKTOP, provider="claude", archived=False, hidden=False,
          remote=False, groups=(), unread=False, cowork=False, members=(), kept_from=""):
    return SessionInfo(source=source, key=key, title=key, cwd="C:\\r", cli_session_id=key,
                       state=state, provider=provider, archived=archived, hidden=hidden,
                       remote=remote, groups=groups, unread=unread, cowork=cowork,
                       member_providers=members, kept_from=kept_from)


CHATS = [
    _info("claude-needs", NEEDS_YOU),
    _info("claude-idle"),
    _info("codex-needs", NEEDS_YOU, source=OWN, provider="codex"),
    _info("codex-api", WORKING, source=OWN, provider="codex-api"),
    _info("copilot-idle", source="command_line", provider="copilot"),
    _info("archived", archived=True),
    _info("hidden", hidden=True),
    _info("both", archived=True, hidden=True),
    _info("work", groups=("Work",)),
]
CONTEXT = sf.Context(CHATS, ["Work", "Home"])


def shown(flt, chats=CHATS):
    return [s.key for s in chats if sf.matches(s, flt)]


def test_the_default_is_every_chat_not_archived_or_hidden():
    assert shown(sf.DEFAULT) == ["claude-needs", "claude-idle", "codex-needs", "codex-api",
                                 "copilot-idle", "work"]
    assert sf.DEFAULT.is_default and sf.describe(sf.DEFAULT, CONTEXT) == ""


def test_everything_is_every_chat():
    assert shown(sf.EVERYTHING) == [s.key for s in CHATS]


def test_several_ticked_in_one_category_and_one_in_another():
    # Claude or Codex (Copilot cleared), needing you: within a category any,
    # across categories all.
    flt = sf.DEFAULT.with_cleared(sf.AI, {"copilot"}).with_cleared(
        sf.STATUS, {"working", "new_reply", "idle"})
    assert shown(flt) == ["claude-needs", "codex-needs"]
    assert sf.describe(flt, CONTEXT) == "Claude or Codex, needs you"


def test_codex_on_api_credits_is_codex_and_members_count():
    only_codex = sf.DEFAULT.with_cleared(sf.AI, {"claude", "copilot"})
    conversation = _info("agents", source="agents", provider="agents", members=("claude", "codex"))
    imported = _info("imp", source="imported", provider="imported", members=("copilot",))
    assert shown(only_codex, CHATS + [conversation, imported]) == [
        "codex-needs", "codex-api", "agents"]


def test_a_new_provider_appears_ticked_and_a_saved_filter_still_shows_it():
    gemini = _info("gemini", source="app_server", provider="gemini")
    context = sf.Context(CHATS + [gemini], [])
    names = [i.name for i in sf.BY_ID[sf.AI].items(context)]
    assert names == ["Claude", "Codex", "GitHub Copilot", "Gemini"]
    not_copilot = sf.SessionFilter.from_json(
        sf.DEFAULT.with_cleared(sf.AI, {"copilot"}).to_json())
    assert sf.matches(gemini, not_copilot)
    # Its source is a type nobody listed either: it shows up named from its id.
    types = [i.name for i in sf.BY_ID[sf.TYPE].items(context)]
    assert "Command line" in types and "Other app" in types


def test_an_unknown_type_is_named_from_its_id():
    assert sf.type_name("browser_extension") == "Browser extension"
    assert sf.ai_name("mistral-le-chat") == "Mistral le chat"


def test_a_chat_that_fits_no_item_shows_only_when_the_category_narrows_nothing():
    unavailable = _info("u", STATUS_UNAVAILABLE, provider="codex")
    assert sf.matches(unavailable, sf.DEFAULT)
    assert not sf.matches(unavailable, sf.DEFAULT.with_cleared(sf.STATUS, {"working"}))


def test_types_and_kept_chats():
    desk = _info("d", remote=True)
    cowork = _info("c", cowork=True)
    term = _info("t", source=TERMINAL)
    kept = _info("k", source=KEPT, kept_from=OWN)
    only_own = sf.DEFAULT.with_cleared(sf.TYPE, {"desktop", "cowork", "terminal"})
    assert shown(only_own, [desk, cowork, term, kept]) == ["k"]  # kept stays in its type (#438)
    only_desktop = sf.DEFAULT.with_cleared(sf.TYPE, {"cowork", "own", "terminal"})
    # Cowork is its own type, and Remote Control is a list of its own.
    assert shown(only_desktop, [desk, cowork, term, kept]) == ["d"]


def test_status_and_idle():
    codex_idle = _info("ci", provider="codex", state=IDLE)
    codex_busy_word = _info("cb", provider="codex", state="other")
    working = _info("w", WORKING, unread=True)
    only_idle = sf.DEFAULT.with_cleared(sf.STATUS, {"needs_you", "working"})
    assert shown(only_idle, [working, codex_idle, codex_busy_word]) == ["ci"]


def test_new_reply_and_remote_control_are_lists_of_their_own():
    """Each is had or not on top of a chat's type and status, so each is a
    list of two, and clearing one item does what the list's name says."""
    remote = _info("r", remote=True)
    plain = _info("p")
    unread = _info("u", WORKING, unread=True)
    assert [i.name for i in sf.BY_ID[sf.REMOTE].items(CONTEXT)] == [
        "On Remote Control", "Not on Remote Control"]
    not_remote = sf.DEFAULT.with_cleared(sf.REMOTE, {"on"})
    assert shown(not_remote, [remote, plain]) == ["p"]
    assert sf.describe(not_remote, CONTEXT) == "not on Remote Control"
    only_remote = sf.DEFAULT.with_cleared(sf.REMOTE, {"off"})
    assert shown(only_remote, [remote, plain]) == ["r"]
    with_reply = sf.DEFAULT.with_cleared(sf.NEW_REPLY, {"without"})
    assert shown(with_reply, [unread, plain]) == ["u"]
    assert sf.describe(with_reply, CONTEXT) == "with a new reply"
    # With Status, as any two lists combine: working and with a new reply.
    both = with_reply.with_cleared(sf.STATUS, {"needs_you", "idle"})
    assert shown(both, [unread, plain, _info("w", WORKING)]) == ["u"]
    wider, added = sf.widen_to_show(not_remote, remote, CONTEXT)
    assert sf.matches(remote, wider) and added == ["on Remote Control"]


def test_show_choices():
    only_archived = sf.DEFAULT.with_cleared(sf.SHOW, {sf.CURRENT, sf.HIDDEN})
    assert shown(only_archived) == ["archived"]  # archived and hidden counts as hidden
    only_hidden = sf.DEFAULT.with_cleared(sf.SHOW, {sf.CURRENT, sf.ARCHIVED})
    assert shown(only_hidden) == ["hidden", "both"]
    assert sf.describe(only_archived, CONTEXT) == "only archived chats"
    assert sf.describe(sf.EVERYTHING, CONTEXT) == "including archived and hidden"
    assert sf.describe(sf.DEFAULT.with_cleared(sf.SHOW, {sf.HIDDEN}), CONTEXT) == \
        "including archived"


def test_groups_ignore_case_and_a_group_called_ungrouped_is_still_a_group():
    chats = [_info("w", groups=("work",)), _info("u"), _info("g", groups=("Ungrouped",))]
    context = sf.Context(chats, ["Work", "Ungrouped"])
    only_work = sf.DEFAULT.with_cleared(
        sf.GROUP, {sf.UNGROUPED, sf.group_id("Ungrouped")})
    assert shown(only_work, chats) == ["w"]
    only_ungrouped = sf.DEFAULT.with_cleared(
        sf.GROUP, {sf.group_id("Work"), sf.group_id("Ungrouped")})
    assert shown(only_ungrouped, chats) == ["u"]
    assert [i.name for i in sf.BY_ID[sf.GROUP].items(context)] == ["Ungrouped", "Work",
                                                                   "Ungrouped"]


def test_describe_says_whichever_is_shorter():
    one_cleared = sf.DEFAULT.with_cleared(sf.GROUP, {sf.group_id("Home")})
    assert sf.describe(one_cleared, CONTEXT) == "ungrouped or group Work"  # two ticked: named
    more = sf.Context(CHATS, ["Work", "Home", "Garden"])
    assert sf.describe(one_cleared, more) == "every group except Home"
    statuses = sf.DEFAULT.with_cleared(sf.STATUS, {"idle"})
    assert sf.describe(statuses, CONTEXT) == "needs you or working"  # two ticked: named
    types = sf.DEFAULT.with_cleared(sf.TYPE, {"terminal"})
    assert sf.describe(types, CONTEXT) == "every session type except terminal"
    nothing = sf.DEFAULT.with_cleared(sf.AI, {"claude", "codex", "copilot"})
    assert sf.describe(nothing, CONTEXT) == "nothing checked under AI"
    # Clearing something no chat or list has doesn't narrow anything.
    assert sf.describe(sf.DEFAULT.with_cleared(sf.AI, {"nobody"}), CONTEXT) == ""


def test_summary_said_and_what_was_left_out():
    total = len(CHATS)
    assert sf.left_out(CHATS, sf.DEFAULT) == "3 archived or hidden not shown"
    assert sf.summary(sf.DEFAULT, CONTEXT, 6) == f"6 of {total}, 3 archived or hidden not shown"
    flt = sf.DEFAULT.with_cleared(sf.AI, {"claude", "copilot"})
    assert sf.summary(flt, CONTEXT, 2, matching="fix") == \
        f'Codex, matching "fix", 2 of {total}, 3 archived or hidden not shown'
    # The default says what it leaves out once, not twice.
    assert sf.said(sf.DEFAULT, CONTEXT, 6) == (
        f"Showing all chats except archived and hidden: 6 of {total} chats.")
    assert sf.said(sf.DEFAULT, CONTEXT, 1, matching="fix") == (
        f'Showing all chats except archived and hidden, matching "fix": 1 of {total} chats.')
    nothing = sf.DEFAULT.with_cleared(sf.AI, {"claude", "codex", "copilot"})
    assert sf.said(nothing, CONTEXT, 0) == (
        f"Nothing to show: nothing checked under AI. 0 of {total} chats.")
    assert sf.said(sf.EVERYTHING, CONTEXT, total) == (
        f"Showing all chats, including archived and hidden: {total} of {total} chats.")
    only_archived = sf.DEFAULT.with_cleared(sf.SHOW, {sf.CURRENT, sf.HIDDEN})
    assert sf.said(only_archived, CONTEXT, 1) == (
        f"Showing only archived chats: 1 of {total} chats, 2 hidden not shown.")
    codex = sf.DEFAULT.with_cleared(sf.AI, {"claude", "copilot"}).with_cleared(sf.SHOW, ())
    assert sf.said(codex, CONTEXT, 2) == (
        f"Showing Codex, including archived and hidden: 2 of {total} chats.")
    # Nothing left out and everything shown: the list's name adds nothing.
    plain = sf.Context([_info("a")], [])
    assert sf.summary(sf.DEFAULT, plain, 1) == ""
    assert sf.left_out(CHATS, sf.DEFAULT.with_cleared(sf.SHOW, {sf.HIDDEN})) == \
        "2 hidden not shown"


def test_f5s_brief_line_has_one_total_and_nothing_left_out():
    # #908: F5 says the filter's line with one total, then the list's own
    # counts, so it doesn't add what's left out as a third.
    total = len(CHATS)
    needs = sf.DEFAULT.with_cleared(sf.STATUS, {"working", "idle"})
    assert sf.said(needs, CONTEXT, 2, brief=True) == f"Showing needs you: 2 of {total}."
    codex = sf.DEFAULT.with_cleared(sf.AI, {"claude", "copilot"})
    assert sf.said(codex, CONTEXT, 2, matching="fix", brief=True) == (
        f'Showing Codex, matching "fix": 2 of {total}.')
    assert sf.said(sf.DEFAULT, CONTEXT, 1, matching="fix", brief=True) == (
        f'Showing all chats except archived and hidden, matching "fix": 1 of {total}.')
    nothing = sf.DEFAULT.with_cleared(sf.AI, {"claude", "codex", "copilot"})
    assert sf.said(nothing, CONTEXT, 0, brief=True) == (
        f"Nothing to show: nothing checked under AI. 0 of {total}.")
    # Not brief, as a filter is chosen: unchanged.
    assert sf.said(codex, CONTEXT, 2).endswith("archived or hidden not shown.")


def test_state_counts_agree_in_number():
    assert announce.state_counts(1, 0) == "1 needs you, 0 working."
    assert announce.state_counts(2, 3) == "2 need you, 3 working."
    assert announce.session_counts(10, 2, 0) == "10 sessions: 2 need you, 0 working."


def test_count_line():
    assert sf.count_line(sf.DEFAULT, CONTEXT) == f"Shows 6 of {len(CHATS)} chats."
    nothing = sf.DEFAULT.with_cleared(sf.STATUS, {i for i, _n in sf.STATUSES})
    assert sf.count_line(nothing, CONTEXT) == "Shows 0 chats: nothing checked under Status."


def test_saved_filters_round_trip_and_keep_categories_this_release_does_not_know():
    flt = sf.DEFAULT.with_cleared(sf.AI, {"copilot"}).with_cleared("model", {"gpt-5"})
    again = sf.SessionFilter.from_json(flt.to_json())
    assert again == flt and hash(again) == hash(flt)
    assert again.to_json()["model"] == ["gpt-5"]
    assert sf.SessionFilter.from_json("junk") is None
    assert sf.SessionFilter.from_json({"ai": ["copilot", 3]}).cleared_in(sf.AI) == {"copilot"}
    # Show saved explicitly: a later change of its default doesn't change it.
    assert sf.DEFAULT.to_json()["show"] == ["archived", "hidden"]


def test_widen_to_show_ticks_only_what_is_needed():
    flt = sf.DEFAULT.with_cleared(sf.AI, {"claude", "copilot"}).with_cleared(
        sf.STATUS, {"idle", "working", "new_reply"})
    target = _info("arch", provider="claude", archived=True, state=NEEDS_YOU)
    wider, added = sf.widen_to_show(flt, target, CONTEXT)
    assert sf.matches(target, wider)
    assert added == ["Claude", "archived chats"]
    assert wider.cleared_in(sf.AI) == {"copilot"}
    assert wider.cleared_in(sf.STATUS) == flt.cleared_in(sf.STATUS)  # status already fit
    unavailable = _info("u", STATUS_UNAVAILABLE)
    wider, added = sf.widen_to_show(flt.with_cleared(sf.AI, ()), unavailable, CONTEXT)
    assert sf.matches(unavailable, wider) and added == ["every status"]


def test_without_status_for_express():
    flt = sf.DEFAULT.with_cleared(sf.STATUS, {"idle"}).with_cleared(sf.AI, {"codex"})
    assert sf.without(flt, sf.STATUS) == sf.DEFAULT.with_cleared(sf.AI, {"codex"})


def test_renamed_and_deleted_groups():
    flt = sf.DEFAULT.with_cleared(sf.GROUP, {sf.group_id("Home"), sf.UNGROUPED})
    renamed = sf.rename_groups(flt, {"Home": "House"})
    assert renamed.cleared_in(sf.GROUP) == {sf.group_id("House"), sf.UNGROUPED}
    assert sf.rename_groups(flt, {"Other": "X"}) is flt
    # Home missing: it stays cleared (it may be back at the next read, and it
    # hides nothing meanwhile); Work is still ticked, so nothing resets.
    assert sf.drop_missing_groups(flt, ["Work"]) == (flt, False)
    # Only Work was ticked, and Work is deleted: every group again, said once.
    only_work = sf.DEFAULT.with_cleared(sf.GROUP, {sf.UNGROUPED, sf.group_id("Home")})
    dropped, reset = sf.drop_missing_groups(only_work, ["Home"], before=["Work", "Home"])
    assert reset and dropped.cleared_in(sf.GROUP) == frozenset()
    # Nothing ticked on purpose, and nothing deleted: left as it is.
    everything_cleared = sf.DEFAULT.with_cleared(
        sf.GROUP, {sf.UNGROUPED, sf.group_id("Work"), sf.group_id("Home")})
    assert sf.drop_missing_groups(everything_cleared, ["Work", "Home"],
                                  before=["Work", "Home"]) == (everything_cleared, False)
    # At start-up nobody knows what there was: nothing ticked is reset.
    assert sf.drop_missing_groups(only_work, ["Home"]) == (sf.DEFAULT, True)
    assert sf.drop_missing_groups(flt, ["Work", "Home"]) == (flt, False)


# The old views (#32): each moves to the filter that shows what it showed.
OLD = [
    _info("needs", NEEDS_YOU), _info("working", WORKING), _info("idle"),
    _info("own", source=OWN), _info("remote", remote=True),
    _info("old", archived=True), _info("old-grouped", archived=True, groups=("Work",)),
    _info("grouped", groups=("Work", "Home")),
    _info("hid", hidden=True),
    _info("cowork", cowork=True),
    _info("codex", provider="codex", source="command_line"),
]
OLD_CONTEXT = sf.Context(OLD, ["Work", "Home"])


@pytest.mark.parametrize("view,expected", [
    ("all", ["needs", "working", "idle", "own", "remote", "grouped", "cowork", "codex"]),
    ("bogus", ["needs", "working", "idle", "own", "remote", "grouped", "cowork", "codex"]),
    ("active", ["needs", "working"]),
    ("needs", ["needs"]),
    ("working", ["working"]),
    ("idle", ["idle", "own", "remote", "grouped", "cowork", "codex"]),
    ("desktop", ["needs", "working", "idle", "remote", "grouped", "cowork"]),
    ("cowork", ["cowork"]),
    ("own", ["own"]),
    ("remote", ["remote"]),
    ("ungrouped", ["needs", "working", "idle", "own", "remote", "cowork", "codex"]),
    ("hidden", ["hid"]),
    ("archived", ["old", "old-grouped"]),
    # The one change (#548): a group no longer shows its archived chats
    # unless Show includes them.
    ("group:Work", ["grouped"]),
    ("provider:codex", ["codex"]),
    ("provider:claude", ["needs", "working", "idle", "own", "remote", "grouped", "cowork"]),
])
def test_old_views_become_filters(view, expected):
    assert shown(sf.from_old_view(view, OLD_CONTEXT), OLD) == expected


def test_muse_code_is_named_as_its_app_names_it():
    """Listed once a chat has it, as "Muse Code", not "Muse" (#701)."""
    assert sf.ai_name("muse") == "Muse Code"
