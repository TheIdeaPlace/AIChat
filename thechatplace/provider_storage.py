"""Keep foreign session state out of files understood by Claude-only releases.

Companion files are never opened by 0.1.6. Provider-only edits also avoid
rewriting a legacy file another running release may have updated.
"""
from __future__ import annotations

import errno
import json
import os
import tempfile
import threading
import time
from pathlib import Path


def foreign_key(key: str) -> bool:
    prefix, separator, _ = key.partition(":")
    return bool(separator) and prefix not in ("own", "terminal")


class PartitionedFile:
    def __init__(self, path: Path):
        self.path = path
        self.foreign_path = path.with_name("provider-" + path.name)
        self._legacy = None

    def read_foreign(self):
        try:
            raw = json.loads(self.foreign_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        if not isinstance(raw, dict):
            raise ValueError(f"Invalid provider data in {self.foreign_path}")
        return raw

    def baseline(self, legacy):
        self._legacy = legacy

    def save(self, legacy, foreign, *, force_legacy=False):
        # Preserve foreign data first, before removing it from a mixed file.
        try:
            previous = self.foreign_path.read_bytes()
        except FileNotFoundError:
            previous = None
        self._write(self.foreign_path, foreign)
        try:
            if force_legacy or legacy != self._legacy or not self.path.exists():
                self._write(self.path, legacy)
        except Exception:
            if force_legacy:
                # Migration keeps the copied provider data as well as the
                # untouched original, so it can be safely retried.
                raise
            # An edit is not committed if only its provider half was saved.
            # Restore the exact prior companion before callers undo memory.
            if previous is None:
                self.foreign_path.unlink(missing_ok=True)
            else:
                self._replace(self.foreign_path, previous)
            raise
        self._legacy = legacy

    @staticmethod
    def _write(path, payload):
        PartitionedFile._replace(path, json.dumps(payload, indent=2, ensure_ascii=False).encode('utf-8'))

    @staticmethod
    def _replace(path, contents):
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=path.stem + "-", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(contents)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)


def why(exc) -> str:
    """Why a save failed, in the system's words alone ("Access is denied").
    str(exc) adds an error number and the paths of the temporary file and the
    real one, all of it read out."""
    if isinstance(exc, FileExistsError) and exc.filename is None:
        # tempfile, on Windows, in a folder that can't be written to: it takes
        # each refusal for a name in use, and gives up with "No usable
        # temporary file name found" (platform_paths limits how many it tries).
        return os.strerror(errno.EACCES)
    return getattr(exc, "strerror", None) or str(exc)


def not_kept(exc, several: bool = False) -> str:
    """What follows a choice that's in use but couldn't be saved, without the
    full stop before it: "Sessions sorted by title" + this."""
    return (f", but couldn't be saved, so {'they last' if several else 'it lasts'} until you "
            f"close The Chat Place: {why(exc)}")


def atomic_write_json(path, payload):
    """Public atomic writer for provider companion stores."""
    PartitionedFile._write(path, payload)


class CodexPlanStore:
    """Latest live plan captured here, never a write to provider history (#318)."""

    # All instances share this lock: readers and the runtime use separate
    # stores, but Windows cannot replace a target held open by either reader.
    _io_lock = threading.RLock()

    @staticmethod
    def _retry_sharing(action):
        for attempt in range(5):
            try:
                return action()
            except PermissionError:
                if attempt == 4:
                    raise
                # Other processes (or antivirus) can also hold the target.
                # Retry this save now, including a turn's final notification.
                time.sleep(.01 * 2 ** attempt)

    def __init__(self, root=None):
        from .platform_paths import app_data_dir
        self.root = Path(root) if root is not None else app_data_dir() / 'provider-tasks' / 'codex'

    def _path(self, native_id):
        import hashlib
        return self.root / (hashlib.sha256(native_id.encode('utf-8')).hexdigest() + '.json')

    def save(self, native_id, turn_id, tasks):
        payload = {'provider': 'codex', 'native_id': native_id, 'turn_id': turn_id,
                   'tasks': [{'task_id': t.task_id, 'subject': t.subject, 'status': t.status} for t in tasks]}
        with self._io_lock:
            self._retry_sharing(lambda: PartitionedFile._write(self._path(native_id), payload))

    def remove(self, native_id):
        with self._io_lock:
            self._retry_sharing(lambda: self._path(native_id).unlink(missing_ok=True))

    def load(self, native_id):
        with self._io_lock:
            return self._load(native_id)

    def _load(self, native_id):
        from .tasklist import TaskStep, TASK_STATUSES
        try:
            raw = json.loads(self._path(native_id).read_text(encoding='utf-8'))
            if (not isinstance(raw, dict) or raw.get('provider') != 'codex'
                    or raw.get('native_id') != native_id or not isinstance(raw.get('turn_id'), str)
                    or not raw['turn_id'] or not isinstance(raw.get('tasks'), list)
                    or len(raw['tasks']) > 256):
                return '', ()
            tasks = []
            for step in raw['tasks']:
                if (not isinstance(step, dict)
                        or any(not isinstance(step.get(k), str) or not step[k].strip()
                               for k in ('task_id', 'subject', 'status'))
                        or len(step['subject']) > 4096 or len(step['task_id']) > 256
                        or step['status'] not in TASK_STATUSES):
                    return '', ()
                tasks.append(TaskStep(step['task_id'], step['subject'], status=step['status']))
            if len({t.task_id for t in tasks}) != len(tasks):
                return '', ()
            return raw['turn_id'], tuple(tasks)
        except (OSError, ValueError, UnicodeError):
            return '', ()
