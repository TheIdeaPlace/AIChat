"""Muse Code is called Muse Code wherever its name is shown or said, never
"Muse" alone (Kelly's December 30 review of #701): the provider ID
capitalised made "New Muse chat" in Send Reply to Another Chat, "History:
read from Muse" in Properties, and a bug report counted its chats as Other.
Windowless; synthetic chats only."""
from thechatplace import bugreport, properties, relay
from thechatplace.own_store import OwnSession


def _muse_chat():
    return OwnSession("019a84c2-a1f0-7e3b-9c1e-0000000000aa", "Synthetic Muse", "C:\\work",
                      provider="muse", started=True).to_info()


def test_send_reply_to_another_chat_offers_a_new_muse_code_chat():
    assert relay.provider_name("muse") == "Muse Code"
    assert relay.new_target_label("muse") == "New Muse Code chat"


def test_properties_say_where_a_muse_code_chats_history_is_read_from():
    lines = properties.session_properties(_muse_chat())
    assert any(line.endswith("from Muse Code") for line in lines), lines
    assert not any(line.endswith("from Muse") for line in lines)


def test_a_bug_report_counts_muse_code_chats_by_name():
    counts = bugreport.session_counts([_muse_chat()])
    assert "Muse Code" in counts and "Other" not in counts
