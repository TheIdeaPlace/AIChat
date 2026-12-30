"""Saving into a folder Windows won't let us write to fails at once. tempfile
took the refusal for a name in use and tried two billion more, and the window
hung (found checking 0.6.9 with JAWS: a session renamed with the folder locked)."""
import subprocess
import sys
import threading

import pytest

from thechatplace import platform_paths  # noqa: F401 - sets the limit, as in the app
from thechatplace.provider_storage import atomic_write_json, not_kept, why


def test_why_a_save_failed_is_said_plainly():
    gave_up = FileExistsError(17, "No usable temporary file name found")
    assert why(gave_up) == "Permission denied"
    assert why(PermissionError(13, "Permission denied", "C:\\a\\titles.json")) == "Permission denied"
    assert why(OSError("disk full")) == "disk full"
    assert not_kept(gave_up) == (", but couldn't be saved, so it lasts until you close The Chat "
                                 "Place: Permission denied")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' tempfile only")
def test_a_save_that_isnt_allowed_fails_rather_than_hanging(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    # Everyone (S-1-1-0) is denied new files here, whoever runs the tests.
    subprocess.run(["icacls", str(folder), "/deny", "*S-1-1-0:(WD)"], check=True,
                   capture_output=True)
    said = []

    def save():
        try:
            atomic_write_json(folder / "titles.json", {"a": 1})
            said.append("saved")
        except OSError as exc:
            said.append(exc)
    try:
        saving = threading.Thread(target=save, daemon=True)
        saving.start()
        saving.join(20)
        assert said, "the save never came back"
        assert isinstance(said[0], OSError)
        # tempfile's own is "No usable temporary file name found".
        assert why(said[0]) == "Permission denied"
    finally:
        subprocess.run(["icacls", str(folder), "/remove:d", "*S-1-1-0"], check=True,
                       capture_output=True)
