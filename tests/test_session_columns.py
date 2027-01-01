"""The session list's columns, and its status views (#134), now the filter's
Status (#548), without wx."""
import json

import pytest

from thechatplace import session_filter as sf
from thechatplace.sessions import (DEFAULT_FIELDS, DESKTOP, FIELD_IDS, FIELDS,
                                   NEEDS_YOU, OWN, WORKING, SessionInfo, clean_fields,
                                   field_short_name)
from thechatplace.speech import SpeechSettings
from old_views import in_view

NOW = 1_800_000_000_000


def _info(key="x", **extra):
    values = dict(source=DESKTOP, key=key, title="Fix the build", cwd="C:\\G\\Repo",
                  cli_session_id=key, last_activity_ms=NOW - 5 * 60_000)
    values.update(extra)
    return SessionInfo(**values)


# -- the row text --------------------------------------------------------------------


def test_the_default_row_identifies_the_provider_and_source():
    info = _info(source=OWN, state=NEEDS_YOU, detail="Pick a name", unread=True, remote=True,
                 groups=("Work",))
    line = ("Fix the build, Claude, Claude subscription, Repo, needs you: Pick a name, new reply, "
            "active 5 minutes ago, "
            "Chat Place session, Remote Control, group Work")
    assert info.list_line(NOW) == line
    assert info.list_line(NOW, DEFAULT_FIELDS) == line


def test_the_row_follows_the_chosen_order_and_leaves_out_the_rest():
    info = _info(state=WORKING, unread=True)
    assert info.list_line(NOW, ["status", "new_reply", "title"]) == \
        "working, new reply, Fix the build"
    assert info.list_line(NOW, ["activity", "folder"]) == "active 5 minutes ago, Repo"


def test_a_column_with_nothing_to_say_is_skipped():
    info = _info()  # not unread, not remote, no groups
    assert info.list_line(NOW, ["new_reply", "status", "remote", "groups"]) == "idle"


def test_a_row_with_nothing_to_say_reads_the_title_rather_than_nothing():
    assert _info().list_line(NOW, ["new_reply", "archived"]) == "Fix the build"
    assert _info(title="").list_line(NOW, ["hidden"]) == "Untitled session"


def test_cowork_and_chat_place_kind_is_one_column():
    assert _info(cowork=True, cowork_folder="Taxes").list_line(NOW, ["kind", "folder"]) == \
        "Cowork session, Taxes"


def test_every_column_has_a_name_and_a_short_name():
    # Provider, Charged to (#658, just after it) and Kind are regular
    # defaults; Started and Last message are optional.
    assert [f for f in FIELD_IDS if f not in ("started", "last_message")] == DEFAULT_FIELDS
    assert FIELD_IDS.index("charged") == FIELD_IDS.index("provider") + 1
    assert field_short_name("charged") == "Charged to"
    assert len(set(FIELD_IDS)) == len(FIELDS)
    assert field_short_name("last_message") == "Last message"
    assert field_short_name("status") == "Status"
    assert field_short_name("kind") == "Kind"
    assert field_short_name("new_reply") == "New reply"


# -- the saved order -----------------------------------------------------------------


@pytest.mark.parametrize("raw,expected", [
    (["status", "title"], ["status", "title"]),
    (["status", "from_a_newer_version", "title"], ["status", "title"]),  # unknown: dropped
    (["title", "title", "status"], ["title", "status"]),  # each once
    (["title", 3, None, {"a": 1}], ["title"]),
    ([], DEFAULT_FIELDS),  # nothing left: the default, never an empty row
    (["only_unknown"], DEFAULT_FIELDS),
    ("status,title", DEFAULT_FIELDS),
    (None, DEFAULT_FIELDS),
])
def test_clean_fields(raw, expected):
    assert clean_fields(raw) == expected


def test_the_order_is_saved_and_loaded(tmp_path):
    path = tmp_path / "settings.json"
    settings = SpeechSettings()
    assert settings.session_fields == DEFAULT_FIELDS
    settings.session_fields = ["status", "title", "folder"]
    settings.save(path)
    assert SpeechSettings.load(path).session_fields == ["status", "title", "folder"]


def test_a_missing_or_corrupt_settings_file_gives_the_default_order(tmp_path):
    assert SpeechSettings.load(tmp_path / "nothing.json").session_fields == DEFAULT_FIELDS
    path = tmp_path / "settings.json"
    path.write_text("{not json", encoding="utf-8")
    assert SpeechSettings.load(path).session_fields == DEFAULT_FIELDS
    path.write_text(json.dumps({"session_fields": "status"}), encoding="utf-8")
    assert SpeechSettings.load(path).session_fields == DEFAULT_FIELDS
    # An older settings file, from before columns, keeps everything else.
    path.write_text(json.dumps({"session_view": "needs"}), encoding="utf-8")
    loaded = SpeechSettings.load(path)
    assert loaded.session_fields == DEFAULT_FIELDS and loaded.session_view == "needs"


def test_a_newer_versions_columns_are_ignored_on_load(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"session_fields": ["model", "status", "title"]}),
                    encoding="utf-8")
    assert SpeechSettings.load(path).session_fields == ["status", "title", "favorite", "provider",
                                                        "charged", "cost"]


def test_default_settings_do_not_share_one_list():
    first, second = SpeechSettings(), SpeechSettings()
    first.session_fields.remove("title")
    assert second.session_fields == DEFAULT_FIELDS


# -- the status views ----------------------------------------------------------------


SESSIONS = [
    _info("needs", state=NEEDS_YOU), _info("working", state=WORKING), _info("idle"),
    _info("replied", source=OWN, unread=True),
    _info("replied-working", source=OWN, state=WORKING, unread=True),
    _info("old", archived=True, unread=True), _info("hid", hidden=True, state=WORKING),
]


@pytest.mark.parametrize("view,expected", [
    ("working", ["working", "replied-working"]),
    ("new_reply", ["replied", "replied-working"]),
    ("idle", ["idle", "replied"]),
    ("needs", ["needs"]),
])
def test_status_views(view, expected):
    assert [s.key for s in SESSIONS if in_view(s, view)] == expected


def test_status_is_a_filter_category_and_an_old_view_is_still_read(tmp_path):
    items = sf.BY_ID[sf.STATUS].items(sf.Context())
    assert [(i.name, i.spoken) for i in items] == [
        ("Needs you", "needs you"), ("Working", "working"), ("Idle", "idle")]
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"session_view": "new_reply"}), encoding="utf-8")
    assert SpeechSettings.load(path).session_view == "new_reply"  # becomes the filter


def test_filter_sessions_access_keys_are_all_different():
    labels = [c.label for c in sf.CATEGORIES] + ["&Count:", "&Reset"]
    keys = [label[label.index("&") + 1].lower() for label in labels]
    assert len(keys) == len(set(keys))


def test_provider_and_kind_columns_are_on_by_default_for_every_provider():
    from thechatplace.sessions import FIELD_PROVIDER

    assert FIELD_PROVIDER in DEFAULT_FIELDS
    assert "kind" in DEFAULT_FIELDS
    assert _info().field_values()[FIELD_PROVIDER] == "Claude"
    codex = _info(provider="codex", key="codex:x")
    assert codex.field_values()[FIELD_PROVIDER] == "Codex"
    assert "Codex" in codex.list_line(fields=["title", FIELD_PROVIDER])


@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_provider_views_match_backend_and_keep_hidden_archived_rules(provider):
    info = _info(provider=provider)
    assert in_view(info, "provider:" + provider)
    assert not in_view(info, "provider:" + ("codex" if provider == "claude" else "claude"))
    info.archived = True
    assert not in_view(info, "provider:" + provider)
    info.archived = False
    info.hidden = True
    assert not in_view(info, "provider:" + provider)


def test_codex_unknown_state_is_not_an_idle_chat():
    assert not in_view(_info(provider="codex", state="status unavailable"), "idle")
    assert in_view(_info(provider="codex", state="idle"), "idle")


def test_codex_unknown_state_omitted_from_default_row_but_available_as_selected_column():
    info = _info(provider='codex', state='status unavailable')
    assert 'status unavailable' not in info.list_line(NOW)
    assert 'status unavailable' not in info.list_line(NOW, DEFAULT_FIELDS)
    assert 'status unavailable' in info.list_line(NOW, ['title', 'status'])
    assert info.field_values(NOW)['status'] == 'status unavailable'
    info.state = 'idle'
    assert 'idle' in info.list_line(NOW)


@pytest.mark.parametrize('codex_enabled', [False, True])
def test_older_custom_columns_gain_provider_once_without_losing_choices(tmp_path, codex_enabled):
    path = tmp_path / 'settings.json'
    original = {'session_fields': ['last_message', 'status', 'title', 'kind'],
                'codex_enabled': codex_enabled, 'announce_own': False}
    path.write_text(json.dumps(original), encoding='utf-8')
    settings = SpeechSettings.load(path)
    assert settings.session_fields == ['last_message', 'status', 'title', 'favorite', 'provider',
                                       'charged', 'cost', 'kind']
    assert not settings.announce_own
    assert json.loads(path.read_text()) == original  # loading never overwrites the old file
    settings.save(path)
    assert SpeechSettings.load(path).session_fields == settings.session_fields
    settings.session_fields.remove('provider')
    settings.save(path)
    assert 'provider' not in SpeechSettings.load(path).session_fields


def test_existing_provider_position_is_preserved_on_upgrade(tmp_path):
    path = tmp_path / 'settings.json'
    columns = ['provider', 'title', 'started', 'last_message']
    path.write_text(json.dumps({'session_fields': columns}), encoding='utf-8')
    # Charged to (#658) goes in once, just after Provider.
    assert SpeechSettings.load(path).session_fields == [
        'provider', 'charged', 'cost', 'title', 'favorite', 'started', 'last_message']


@pytest.mark.parametrize('provider', ['claude', 'codex', 'ollama'])
@pytest.mark.parametrize('source,kind', [('own', 'Chat Place session'),
    ('desktop', 'desktop app session'), ('terminal', 'terminal session'),
    ('external', 'external session')])
def test_kind_describes_source_independently_of_provider(provider, source, kind):
    values = _info(provider=provider, source=source).field_values(NOW)
    assert values['kind'] == kind
    assert values['provider'] == provider.capitalize()


def test_upgrade_without_title_places_provider_first(tmp_path):
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps({'session_fields': ['status', 'last_message']}))
    assert SpeechSettings.load(path).session_fields == ['favorite', 'provider', 'charged',
                                                        'cost', 'status', 'last_message']


def test_charged_to_is_added_once_and_a_removal_is_kept(tmp_path):
    # Kelly's rule for Provider holds for Charged to (#658): added once to
    # older choices, and never put back after you remove it.
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps({'session_fields': ['title', 'provider', 'status'],
                                'provider_column_added': True}))
    settings = SpeechSettings.load(path)
    assert settings.session_fields == ['title', 'favorite', 'provider', 'charged', 'cost',
                                       'status']
    settings.session_fields.remove('charged')
    settings.save(path)
    assert json.loads(path.read_text())['charged_column_added'] is True
    assert 'charged' not in SpeechSettings.load(path).session_fields
    # A new install that removes it keeps it removed too.
    fresh = SpeechSettings()
    fresh.session_fields.remove('charged')
    fresh.save(path)
    assert 'charged' not in SpeechSettings.load(path).session_fields


@pytest.mark.parametrize('saved,expected', [
    (['status', 'title', 'folder'], ['status', 'title', 'charged', 'cost', 'folder']),
    (['status', 'folder'], ['charged', 'cost', 'status', 'folder']),
])
def test_charged_to_goes_after_title_or_first_without_provider(tmp_path, saved, expected):
    path = tmp_path / 'settings.json'
    # Provider was added before and then removed, and so was Favorite, so only
    # Charged to and Cost are new.
    path.write_text(json.dumps({'session_fields': saved, 'provider_column_added': True,
                                'favorite_column_added': True}))
    assert SpeechSettings.load(path).session_fields == expected


def test_default_columns_read_provider_after_title_and_favorite():
    assert DEFAULT_FIELDS[:3] == ['title', 'favorite', 'provider']
