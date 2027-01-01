"""Local references (#253), with real temporary files and no wx windows."""
import html
import subprocess
import sys
import types

import pytest

from markers import windows_paths
from thechatplace import lists, platform_paths
from thechatplace.local_files import BLOCKED_SUFFIXES, file_url, local_path
from thechatplace.message_links import FoundLink, links_in_text
from thechatplace.rendering import message_page
from thechatplace.transcript import ASSISTANT, ChatMessage


@windows_paths
@pytest.mark.parametrize('text, expected, code', [
    (r'Open C:\x\notes.txt.', r'C:\x\notes.txt', False),
    (r'(C:\x\notes.txt).', r'C:\x\notes.txt', False),
    ('C:/x/notes.txt:12', r'C:\x\notes.txt', False),
    (r'C:\x\y.cs:12:4', r'C:\x\y.cs', False),
    (r'\\server\share\notes.txt', r'\\server\share\notes.txt', False),
    ('file:///C:/x/my%20notes.txt.', r'C:\x\my notes.txt', False),
    ('file:C:/x/notes.txt', r'C:\x\notes.txt', False),
    ('file://server/share/my%20notes.txt', r'\\server\share\my notes.txt', False),
    # Spaces in inline code: a link only when it's on this computer (#253),
    # in test_a_full_path_with_spaces_that_is_on_this_computer_is_a_link.
    (r'`C:\x\notes.txt`', r'C:\x\notes.txt', True),
    (r'``C:\x\notes.txt``', r'C:\x\notes.txt', True),
    (r'<C:\my folder\notes.txt>', r'C:\my folder\notes.txt', False),
    ('"C:\\my folder\\notes.txt".', r'C:\my folder\notes.txt', False),
    ("'C:\\my folder\\notes.txt'", r'C:\my folder\notes.txt', False),
    (r'[notes](C:\my folder\notes.txt)', r'C:\my folder\notes.txt', False),
    (r'[notes](<C:\my folder\notes.txt>)', r'C:\my folder\notes.txt', False),
    (r'[notes](C:\x\notes.txt "title")', r'C:\x\notes.txt', False),
    ('[notes](file:///C:/my%20folder/notes.txt)', r'C:\my folder\notes.txt', False),
    (r'C:\x\thing_(one).txt).', r'C:\x\thing_(one).txt', False),
    (r'**C:\x\notes.txt**', r'C:\x\notes.txt', False),
    (r'_C:\x\notes.txt_', r'C:\x\notes.txt', False),
    (r'C:\x\notes.txt_', r'C:\x\notes.txt_', False),
    (r'C:\x\notes.txt~', r'C:\x\notes.txt~', False),
    ('C:/', 'C:\\', False),
    ('```text\nC:\\x\\notes.txt\n```', r'C:\x\notes.txt', True),
])
def test_windows_recognition(text, expected, code):
    found = links_in_text(text)
    assert len(found) == 1
    assert found[0][0] == expected and found[0][2] == code


@pytest.mark.parametrize('text', [
    'a/b', '0.6.2', '10:30', '1.2/3.4', 'https://host/a/b',
    'https://host/C:/path.txt', 'mailto:me@example.com', '#heading',
])
def test_no_false_file_references(text, tmp_path):
    assert not [url for url, _, _ in links_in_text(text, str(tmp_path)) if local_path(url)]


@windows_paths
def test_bare_paths_do_not_guess_spaces():
    assert links_in_text(r'C:\my folder\notes.txt')[0][0] == r'C:\my'


def test_relative_paths_use_only_the_known_session_folder(tmp_path):
    text = '`QuickMail/Views/MainWindow.xaml.cs:2687` and [other](src/other.py)'
    assert links_in_text(text) == []
    assert [p for p, _, _ in links_in_text(text, str(tmp_path))] == [
        str(tmp_path / 'QuickMail' / 'Views' / 'MainWindow.xaml.cs'),
        str(tmp_path / 'src' / 'other.py'),
    ]
    assert links_in_text('[readme](README.md)', str(tmp_path))[0][0] == str(tmp_path / 'README.md')


@pytest.mark.parametrize('code', [
    'winget install Kitware.CMake', 'pip install requests.adapters', 'cargo build --release.x',
    'directcut-rs.exe', 'build.bat', 'setup.ps1:3', 'installer.msi',
])
def test_commands_in_inline_code_stay_code(code, tmp_path):
    """A command in backticks isn't a file in the chat's folder: one with a
    space (".CMake" looked like an extension), or a program run by name."""
    assert links_in_text(f'Run `{code}` first.', str(tmp_path)) == []
    page = message_page('Reply', f'Run `{code}` first.', cwd=str(tmp_path))
    assert 'file:' not in page and f'<code>{html.escape(code)}</code>' in page


def test_files_in_inline_code_are_still_references(tmp_path):
    text = '`src/main.py`, `README.md`, `tools/build.bat` and `bin/app.exe`'
    assert [p for p, _, _ in links_in_text(text, str(tmp_path))] == [
        str(tmp_path / 'src' / 'main.py'), str(tmp_path / 'README.md'),
        str(tmp_path / 'tools' / 'build.bat'), str(tmp_path / 'bin' / 'app.exe')]


@pytest.fixture(autouse=True)
def _fresh_folder_checks():
    """Each test sees the disk as it is, not as an earlier one left it."""
    from thechatplace import platform_paths
    platform_paths.forget_files_in_folders()
    yield
    platform_paths.forget_files_in_folders()


@pytest.mark.parametrize('name', [
    'Program Files/Tool/tool.exe', 'Docs/Budget - 2026.xlsx', 'Notes -draft.txt',
    'example.com backup/index.html', 'Application Support',
])
def test_a_full_path_with_spaces_that_is_on_this_computer_is_a_link(name, tmp_path):
    """Spaces in inline code make it a link only when that file or folder is
    there to open: a dash, ".com" or no extension at all changes nothing."""
    path = tmp_path / name
    if '.' in path.name:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('x', encoding='utf-8')
    else:
        path.mkdir(parents=True)
    assert [p for p, _, _ in links_in_text(f'See `{path}`.')] == [str(path)]


@pytest.mark.parametrize('name', ['Program Files/Tool/tool.exe', 'Docs/Budget - 2026.xlsx'])
def test_a_full_path_with_spaces_that_isnt_here_stays_code(name, tmp_path):
    """Not on this computer, it can't be told from a command, so it stays
    code rather than a "File not found" link."""
    assert links_in_text(f'See `{tmp_path / name}`.') == []


def test_a_full_path_without_spaces_is_a_link_whether_or_not_it_is_here(tmp_path):
    path = tmp_path / 'tool' / 'missing.exe'
    assert [p for p, _, _ in links_in_text(f'See `{path}`.')] == [str(path)]


@pytest.mark.parametrize('code', [
    'pip install -r requirements/dev.txt', 'python "tools/my script.py"',
    '/usr/bin/python3 -m pip install x',
])
def test_no_path_inside_a_command_becomes_a_link(code, tmp_path):
    """A command stays code whole: a path among its words isn't picked up
    by the later passes either, whether or not the file is there."""
    (tmp_path / 'requirements').mkdir()
    (tmp_path / 'requirements' / 'dev.txt').write_text('x', encoding='utf-8')
    assert links_in_text(f'Run `{code}` now.', str(tmp_path)) == []
    assert 'file:' not in message_page('Reply', f'Run `{code}` now.', cwd=str(tmp_path))


@windows_paths
@pytest.mark.parametrize('code', [
    r'C:\Tools\app.exe --help', r'C:\Tools\app.exe build',
    r'C:\Program Files\Git\bin\git.exe status', r'C:\Program Files\Tool\tool.exe /S',
])
def test_a_command_starting_with_a_full_program_path_stays_code(code):
    assert links_in_text(f'Run `{code}` now.') == []


@pytest.mark.parametrize('code', [
    '/usr/bin/git status', '/model opus', '/review 123', '/usr/bin/python3 script.py',
    '/bin/bash build.sh', '/review src/main.py',
])
def test_a_posix_program_or_slash_command_with_words_stays_code(code, tmp_path):
    """A program run with arguments, or a slash command, isn't a file."""
    assert links_in_text(f'Run `{code}` now.', str(tmp_path)) == []


@pytest.mark.parametrize('code', ['./build.sh', '.\\setup.ps1', './scripts/build.sh'])
def test_a_script_run_from_the_folder_is_a_program_named_on_its_own(code, tmp_path):
    """`./build.sh` is how a script is run: code, unless it's in the folder."""
    assert links_in_text(f'Run `{code}` now.', str(tmp_path)) == []
    from thechatplace import platform_paths
    (tmp_path / code[2:]).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / code[2:]).write_text('x', encoding='utf-8')
    platform_paths.forget_files_in_folders()  # found again only after a few seconds otherwise
    assert [p for p, _, _ in links_in_text(f'Run `{code}` now.', str(tmp_path))] == [
        str(tmp_path / code[2:])]


def test_the_folder_check_lives_in_platform_paths_and_is_remembered(tmp_path, monkeypatch):
    """One look at the disk for a name, however often the page is drawn."""
    from thechatplace import platform_paths
    looks = []
    real = platform_paths.os.path.exists
    monkeypatch.setattr(platform_paths.os.path, 'exists',
                        lambda path: looks.append(path) or real(path))
    platform_paths.forget_files_in_folders()
    for _ in range(3):
        links_in_text('Open `My Notes.txt` now.', str(tmp_path))
    assert len(looks) == 1


def _never_looked(monkeypatch):
    from thechatplace import platform_paths

    def touched(path):
        raise AssertionError('looked in a network folder')
    monkeypatch.setattr(platform_paths.os.path, 'exists', touched)


@windows_paths
def test_a_folder_on_a_mapped_network_drive_is_never_looked_in(monkeypatch):
    """Z: mapped to a server that's gone would hold the window for the OS's
    network timeout: a mapped drive is treated as the network it is."""
    from thechatplace import platform_paths
    monkeypatch.setattr(platform_paths, '_drive_is_remote', lambda drive: drive.upper() == 'Z:')
    _never_looked(monkeypatch)
    assert links_in_text('Open `My Notes.txt` now.', 'Z:\\work') == []


@pytest.mark.parametrize('folder', ['/Volumes/NAS/project', '/mnt/share', '/media/me/usb', '/net/server/x'])
def test_a_folder_on_a_mounted_network_share_is_never_looked_in(monkeypatch, folder):
    """On a Mac and Linux a share is mounted under one of these: a server
    that's gone would hold the window just the same."""
    _never_looked(monkeypatch)
    assert links_in_text('Open `My Notes.txt` now.', folder) == []


@windows_paths
def test_a_drive_mapped_later_is_noticed(monkeypatch):
    """A drive letter's type is asked again after a while: one mapped to a
    server since it was first checked is then treated as the network."""
    from thechatplace import platform_paths
    kinds = iter([3, 4])  # DRIVE_FIXED, then DRIVE_REMOTE once it's mapped
    monkeypatch.setattr(platform_paths, '_drive_type', lambda root: next(kinds))
    platform_paths._REMOTE_DRIVES.clear()
    clock = [1000.0]
    monkeypatch.setattr(platform_paths, '_now', lambda: clock[0])
    assert not platform_paths._drive_is_remote('Q:')
    clock[0] += platform_paths._DRIVE_TYPE_SECONDS + 1
    assert platform_paths._drive_is_remote('Q:')


@pytest.mark.parametrize('name', ['My Notes.txt', 'docs/My Report.docx', 'deploy.sh'])
def test_a_file_in_the_chats_folder_is_a_reference_even_with_spaces_or_as_a_script(name, tmp_path):
    """Spaces and a program's extension mean a command only when no such
    file is in the chat's folder: one that's there can be revealed or copied."""
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('x', encoding='utf-8')
    assert [p for p, _, _ in links_in_text(f'I wrote `{name}` for you.', str(tmp_path))] == [
        str(path)]


def _link(path):
    return FoundLink(str(path), '', 'Claude', 0, True)


def test_existing_file_actions_and_file_url(tmp_path, monkeypatch):
    path = tmp_path / 'my notes.txt'
    path.write_text('hello')
    opened, revealed = [], []
    monkeypatch.setattr(platform_paths, 'open_url', opened.append)
    monkeypatch.setattr(platform_paths, 'show_in_folder', revealed.append)
    link = _link(path)
    assert link.can_open and link.file_status.can_reveal
    assert 'file' in link.row() and 'in code' in link.row()
    assert link.why_not() == ''
    platform_paths.open_local_file(path.as_uri())
    platform_paths.open_local_file(str(path), containing=True)
    assert opened == [str(path)] and revealed == [path]


def test_missing_file_is_copy_only_and_rechecked(tmp_path, monkeypatch):
    path = tmp_path / 'gone.txt'
    path.write_text('hello')
    link = _link(path)
    assert link.can_open
    path.unlink()
    monkeypatch.setattr(platform_paths, 'open_url', lambda _: pytest.fail('opened a missing file'))
    missing = _link(path)
    assert not missing.can_open and not missing.file_status.can_reveal
    assert 'not found' in missing.row().lower() and 'copy only' in missing.row().lower()
    for containing in (False, True):
        with pytest.raises(ValueError, match='not found'):
            platform_paths.open_local_file(str(path), containing=containing)


@pytest.mark.parametrize('suffix', sorted(BLOCKED_SUFFIXES))
def test_executable_types_can_only_be_revealed(tmp_path, monkeypatch, suffix):
    path = tmp_path / ('unsafe' + suffix.upper())
    path.touch()
    opened, revealed = [], []
    monkeypatch.setattr(platform_paths, 'open_url', opened.append)
    monkeypatch.setattr(platform_paths, 'show_in_folder', revealed.append)
    link = _link(path)
    assert not link.can_open and link.file_status.can_reveal
    assert 'Executable, script or shortcut type' in link.row()
    with pytest.raises(ValueError, match='Executable'):
        platform_paths.open_local_file(str(path))
    platform_paths.open_local_file(str(path), containing=True)
    assert not opened and revealed == [path]


@windows_paths
def test_network_paths_are_not_touched_while_listing_or_drawing(monkeypatch):
    # An unreachable server holds any filesystem call for the network timeout,
    # on the UI thread; listing and drawing must not make one (#253 review).
    def touched(*_a, **_k):
        raise AssertionError('touched a network path while listing or drawing')
    monkeypatch.setattr(platform_paths.Path, 'resolve', touched)
    monkeypatch.setattr(platform_paths.os.path, 'isabs', touched)
    share = r'\\server\share\notes.txt'
    link = FoundLink(share, '', 'Claude', 0)
    assert link.can_open and link.file_status.can_reveal
    assert link.file_status.kind == 'network' and 'copy only' not in link.row().lower()
    assert 'Network file' in message_page('t', share, heading='Claude')
    script = FoundLink(r'\\server\share\setup.exe', '', 'Claude', 0)
    assert not script.can_open and script.file_status.kind == 'blocked'


@windows_paths
def test_network_path_is_checked_in_full_when_opened(monkeypatch):
    checked = []
    real = platform_paths.local_file_status

    def spy(value, *, quick=False):
        checked.append(quick)
        return real(value, quick=quick)
    monkeypatch.setattr(platform_paths, 'local_file_status', spy)
    monkeypatch.setattr(platform_paths, 'open_url', lambda _: pytest.fail('opened an unchecked file'))
    with pytest.raises(ValueError):
        platform_paths.open_local_file(r'\\no-such-server-for-tcp-tests.invalid\share\x.txt')
    assert checked == [False]


def test_folder_has_only_open_folder_and_copy(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(platform_paths, 'open_local_folder', opened.append)
    status = _link(tmp_path).file_status
    assert not status.can_open and status.can_reveal
    assert status.folder_label == 'Open folder'
    with pytest.raises(ValueError, match='Folder'):
        platform_paths.open_local_file(str(tmp_path))
    platform_paths.open_local_file(str(tmp_path), containing=True)
    assert opened == [str(tmp_path)]


@pytest.mark.parametrize('platform, program', [('darwin', 'osascript'), ('linux', 'xdg-open')])
def test_folder_action_uses_file_manager_not_bundle_default(monkeypatch, platform, program):
    calls = []
    monkeypatch.setattr(platform_paths, 'sys', types.SimpleNamespace(platform=platform))
    monkeypatch.setattr(subprocess, 'Popen', calls.append)
    platform_paths.open_local_folder('/tmp/Example.app')
    assert calls[0][0] == program and calls[0][-1] == '/tmp/Example.app'
    if platform == 'darwin':
        assert 'open folder' in calls[0][2] and '/tmp/Example.app' not in calls[0][2]


def test_symlink_to_script_is_not_opened(tmp_path):
    target = tmp_path / 'script.ps1'
    target.touch()
    link = tmp_path / 'notes.txt'
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip('creating symlinks is unavailable')
    status = platform_paths.local_file_status(str(link))
    assert not status.can_open and status.can_reveal


@pytest.mark.parametrize('info, blocked', [(b'alis' + bytes(28), True),
                                         (bytes(8) + b'\x80\x00' + bytes(22), True),
                                         (bytes(32), False)])
def test_finder_alias_metadata_blocks_extensionless_shortcuts(tmp_path, monkeypatch, info, blocked):
    path = tmp_path / 'Alias or document'
    path.touch()
    monkeypatch.setattr(platform_paths, 'sys', types.SimpleNamespace(platform='darwin'))
    monkeypatch.setattr(platform_paths, '_read_xattr', lambda *args: info)
    assert platform_paths.local_file_status(str(path)).can_open == (not blocked)


@pytest.mark.skipif(sys.platform != 'darwin', reason='macOS reads Finder metadata through libc')
def test_finder_metadata_is_read_on_a_real_mac(tmp_path):
    # The stand-in above hid that os.getxattr doesn't exist on a Mac: every file check raised
    # AttributeError (#253 review). This runs the real read on a plain file, which has no
    # Finder metadata, so it must open.
    path = tmp_path / 'notes.txt'
    path.write_text('hello')
    status = platform_paths.local_file_status(str(path))
    assert status.kind == 'file' and status.can_open


@windows_paths
@pytest.mark.parametrize('value', [r'C:\x\a.txt:stream', r'\\?\C:\x\a.txt',
                                   r'C:\x\NUL.txt', 'file:///C:/x/a%00.txt',
                                   'file:///C:/x/a%E2%80%AE.txt'])
def test_unsafe_paths_are_never_opened(value):
    status = platform_paths.local_file_status(value)
    assert not status.can_open and not status.can_reveal


def test_single_path_code_block_gets_actions_but_copy_stays_exact(tmp_path):
    path = tmp_path / 'my notes.txt'
    path.touch()
    message = ChatMessage(ASSISTANT, f'```text\n{path}\n```\n```sh\necho hi\n```')
    items = lists.build(lists.CODE, lists.SCOPE_MESSAGE, [message], message, [], [], str,
                        cwd=str(tmp_path))
    assert items[0].link.can_open and items[0].copy_text == str(path)
    assert items[1].link is None


def test_list_relative_link_has_policy_in_row_and_details(tmp_path):
    message = ChatMessage(ASSISTANT, '`src/gone.txt:12`')
    (item,) = lists.build(lists.LINKS, lists.SCOPE_CHAT, [message], message, [], [], str,
                         cwd=str(tmp_path))
    assert item.link.file_path == str(tmp_path / 'src' / 'gone.txt')
    assert 'Copy only' in item.row and 'not found' in item.detail


@pytest.mark.parametrize('wrap', ['{}', '`{}`', '[my notes]({})', '<{}>', '"{}"'])
def test_formatted_file_links_keep_text_and_accessible_state(tmp_path, wrap):
    path = tmp_path / 'my notes.txt'
    path.touch()
    value = path.as_uri()
    page = message_page('Reply', wrap.format(value))
    assert f'href="{html.escape(value, quote=True)}"' in page
    assert 'aria-label="' in page and ', file' in page


@windows_paths
def test_formatted_windows_path_keeps_backslashes_and_space():
    path = r'C:\folder with spaces\_notes.txt'
    # In angle brackets: in inline code, a path with spaces that isn't on
    # this computer stays code (#253).
    page = message_page('Reply', f'<{path}>')
    assert f'>{path}</a>' in page and f'href="{file_url(path)}"' in page
    assert 'not found' in page


def test_formatted_relative_paths_and_full_chat(tmp_path):
    from thechatplace.export import reading_page, to_html
    message = ChatMessage(ASSISTANT, '`src/notes.txt:12`')
    expected = file_url(str(tmp_path / 'src' / 'notes.txt'))
    assert expected in message_page('Reply', message.text, cwd=str(tmp_path))
    assert expected in reading_page('Chat', [message], folder=str(tmp_path))
    # Exported HTML has no TCP handler to enforce the local opening policy.
    assert 'href="file:' not in to_html('Chat', [message], folder=str(tmp_path))


def test_formatted_markup_cannot_be_injected_via_file_label(tmp_path):
    page = message_page('Reply', f'[<script>](<{(tmp_path / "a.txt").as_uri()}>)')
    assert '<script>' not in page and '&lt;script&gt;' in page


@windows_paths
def test_fence_language_path_is_text_in_attributes():
    path = r'C:\x\notes.txt'
    page = message_page('Reply', f'```{path}\nx\n```')
    assert 'aria-label="Code block, C:\\x\\notes.txt, 1 line"' in page
    assert '<a ' not in page and 'TCPLOCAL' not in page


@windows_paths
def test_reference_link_label_does_not_create_nested_file_links():
    page = message_page('Reply', '[C:\\x\\notes.txt][r]\n\n[r]: https://example.com')
    assert page.count('<a ') == 1 and 'href="https://example.com"' in page
    assert 'TCPLOCAL' not in page


@windows_paths
def test_long_file_rows_shorten_backslashes_but_keep_copy_whole():
    path = r'C:\Users\kelly\GitHub\website\The-Idea-Place-Projects\email\quickmail-0.8.74.txt'
    link = _link(path)
    assert len(link.address) <= 70 and link.address.endswith('quickmail-0.8.74.txt')
    assert link.url == path and not link.address.endswith('/…/')


@windows_paths
def test_same_file_path_and_url_list_once():
    from thechatplace.message_links import find_links
    message = ChatMessage(ASSISTANT, 'C:\\x\\notes.txt file:///C:/X/notes.txt')
    assert len(find_links([message])) == 1
