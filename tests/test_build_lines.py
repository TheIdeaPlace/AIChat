"""The build command lines agree on what PyInstaller can't find for itself."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: The four places the PyInstaller command line lives (CLAUDE.md).
BUILD_LINES = (".github/workflows/release-thechatplace.yml", "BuildAndRelease/WinBuilds/build_windows.cmd",
               "BuildAndRelease/MacBuilds/build_macos.sh", "BuildAndRelease/LinuxBuilds/build_linux.sh")


def _hidden_imports(path):
    import re
    text = (ROOT / path).read_text(encoding="utf-8")
    return set(re.findall(r"--hidden-import[ =]([A-Za-z0-9_.]+)", text))


def test_the_four_build_command_lines_name_the_same_lazily_imported_modules():
    found = {path: _hidden_imports(path) for path in BUILD_LINES}
    first = found[BUILD_LINES[0]]
    assert all(names == first for names in found.values()), found


def test_the_windows_image_shrinking_is_built_in_and_smoke_tested():
    """Imported only when a Muse Code message is sent with images (#701)."""
    for path in BUILD_LINES:
        assert "thechatplace.ui.image_shrink" in _hidden_imports(path), path
    app = (ROOT / "thechatplace" / "app.py").read_text(encoding="utf-8")
    assert "from .ui.image_shrink import shrink_image" in app
