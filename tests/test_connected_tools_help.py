"""What Connected Tools says when a chat has no tools of the user's (#746).
Windowless: the words alone."""
from pathlib import Path

from thechatplace import connected_tools_help as help_text
from thechatplace.claude_mcp import McpServer
from thechatplace.providers.codex_tools import CodexTool

ROOT = Path(__file__).resolve().parent.parent


def test_codex_says_none_are_set_up_and_where_details_is():
    assert help_text.empty_line("Codex", platform="win32") == (
        "Codex has no connected tools set up yet. Details (Alt+D) says how to add one.")


def test_claude_says_its_folder_has_none():
    assert help_text.empty_line("Claude", {}, platform="win32") == (
        "Claude has no connected tools in this chat's folder. Details (Alt+D) says how to add one.")


def test_the_other_providers_count_is_said_when_known():
    line = help_text.empty_line("Codex", {"Claude": 4, "Codex": 0}, platform="win32")
    assert line == ("Codex has no connected tools set up yet. The last Claude chat you checked "
                    "has 4 connected tools. Details (Alt+D) says how to add one.")
    assert "has 1 connected tool." in help_text.empty_line("Claude", {"Codex": 1}, platform="win32")


def test_no_count_is_said_for_none_or_for_the_same_provider():
    for counts in ({"Claude": 0}, {"Codex": 3}, {"Claude": None}, {"Claude": True}, None):
        assert "last" not in help_text.empty_line("Codex", counts, platform="win32")


def test_a_mac_has_no_access_key_to_name():
    assert help_text.empty_line("Codex", platform="darwin").endswith(
        "set up yet. Details says how to add one.")


def test_each_provider_says_where_its_tools_come_from():
    claude = help_text.empty_help("Claude")
    for where in ("claude mcp add", ".mcp.json", "plugins", "claude.ai"):
        assert where in claude
    codex = help_text.empty_help("Codex")
    assert "codex mcp add" in codex and "ChatGPT" in codex
    for text in (claude, codex):
        assert "Refresh" in text and help_text.GUIDE_SECTION in text and "Help, User Guide" in text
        # No button that does nothing yet: adding one here is #534.
        assert "Add Tool" not in text
    assert "Copilot" in help_text.empty_help("Copilot")


def test_only_the_users_own_tools_count():
    session = CodexTool("ccd_session_mgmt", "connected", off_for_chat=False, is_session_tools=True)
    elsewhere = McpServer("notes", "", missing=True, off_for_new=True)  # not in this folder
    assert elsewhere.not_in_folder
    assert help_text.own_tools([session, elsewhere]) == []
    off = CodexTool("notes", "off")  # set up, only off for this chat
    turned_off = McpServer("github", "", off_for_chat=True, missing=True)
    assert help_text.own_tools([session, off, turned_off]) == [off, turned_off]
    assert help_text.own_tools(None) == []


def test_chatgpts_app_directory_isnt_the_users_until_one_is_connected():
    """``app/list`` gives every app ChatGPT offers (#746 review)."""
    offered = CodexTool("app:a", "needs sign-in or installation", app_id="a", display_name="A")
    connected = CodexTool("app:b", "available", app_id="b", display_name="B")
    chosen = CodexTool("app:c", "needs sign-in or installation", off_for_chat=False,
                       app_id="c", display_name="C")
    gone = CodexTool("app:d", "unavailable", off_for_chat=False, missing=True, app_id="d")
    elsewhere = CodexTool("app:e", "needs sign-in or installation", off_for_chat=False,
                          read_only=True, app_id="e")
    unlisted = CodexTool("Apps unavailable", "Codex could not list apps", read_only=True,
                         display_name="Apps unavailable", placeholder=True)
    assert help_text.own_tools([offered, connected, chosen, gone, elsewhere, unlisted]) == [
        connected, chosen, gone]
    assert help_text.own_tools([offered, unlisted, elsewhere]) == []
    assert unlisted.text() == "Apps unavailable: Codex could not list apps"  # not a server
    assert help_text.not_all_listed([offered, unlisted])
    assert not help_text.not_all_listed([offered, connected]) and not help_text.not_all_listed(None)


def test_apps_that_couldnt_be_listed_arent_said_to_be_none():
    line = help_text.empty_line("Codex", {"Claude": 4}, platform="win32", not_known=True)
    assert line == ("No servers are set up in Codex, and its ChatGPT apps couldn't be listed. The "
                    "last Claude chat you checked has 4 connected tools. Details (Alt+D) says how "
                    "to add one.")


def test_the_user_guide_has_the_section_it_points_to():
    guide = (ROOT / "thechatplace" / "assets" / "user-guide.md").read_text(encoding="utf-8")
    assert f"### {help_text.GUIDE_SECTION}\n" in guide
