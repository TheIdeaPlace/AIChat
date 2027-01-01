"""Check that the Windows portable zip, unzipped, is a folder its updater accepts.

    python tools/check_portable_zip.py releases\\TheChatPlace-windows-Portable.zip

The portable zip updates itself only from a folder holding nothing but its own
entries (``updater.PORTABLE_ENTRIES``, #747). Those are what vpk packs today: a
vpk upgrade or a new ``--packTitle`` would put another name at the top, and every
update after that would be refused. The release workflow runs this after packing,
so that's found in the build rather than by users. Exits 1, naming what's new.
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from thechatplace.updater import PORTABLE_ENTRIES  # noqa: E402


def unexpected_entries(zip_path: Path) -> list:
    """The zip's top-level names the updater wouldn't accept beside it."""
    with zipfile.ZipFile(zip_path) as archive:
        tops = {name.replace("\\", "/").split("/")[0] for name in archive.namelist()}
    return sorted(name for name in tops if name and name.lower() not in PORTABLE_ENTRIES)


def main(argv: list) -> int:
    if len(argv) != 1:
        print(__doc__.strip())
        return 2
    found = unexpected_entries(Path(argv[0]))
    if found:
        print("The portable zip holds names the updater would refuse beside it: "
              f"{', '.join(found)}. Add them to updater.PORTABLE_ENTRIES if vpk now makes them.")
        return 1
    print("The portable zip holds only what the updater accepts.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
