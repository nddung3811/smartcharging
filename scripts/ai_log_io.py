#!/usr/bin/env python3
"""Shared file I/O for the .ai-log writers.

Several processes can write the same log file at the same time (the Claude Code
hook, the Codex wrapper, the manual logger, the Antigravity scanner). On Windows
``O_APPEND`` is not atomic across processes, so two concurrent appends can
interleave and produce a line that is neither valid JSON nor valid UTF-8. Every
writer therefore goes through :func:`append_json_line`, which serialises writers
with an OS-level lock on a sidecar lock file.
"""

import json
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

LOCK_FILE_NAME = ".ai-log.lock"
LOCK_TIMEOUT_SECONDS = 5.0
_LOCK_RETRY_SECONDS = 0.01

if os.name == "nt":
    import msvcrt

    def _try_lock(fd: int) -> bool:
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False

    def _unlock(fd: int) -> None:
        try:
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        except OSError:
            pass

else:
    import fcntl

    def _try_lock(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def _unlock(fd: int) -> None:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass


def lock_file_for(target: Path) -> Path:
    """One lock per log directory, shared by every file in it."""
    return target.parent / LOCK_FILE_NAME


@contextmanager
def file_lock(lock_file: Path, timeout: float = LOCK_TIMEOUT_SECONDS) -> Iterator[bool]:
    """Best-effort exclusive lock; yields True when the lock was acquired.

    Logging must never break the calling tool, so a lock that cannot be taken
    within ``timeout`` is skipped instead of raising: an interleaved line is
    recoverable (submit_log quarantines it), a crashed hook is not.
    """
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock_file, os.O_RDWR | os.O_CREAT, 0o666)
    acquired = False
    deadline = time.monotonic() + timeout
    try:
        while True:
            acquired = _try_lock(fd)
            if acquired or time.monotonic() >= deadline:
                break
            time.sleep(_LOCK_RETRY_SECONDS)
        yield acquired
    finally:
        if acquired:
            _unlock(fd)
        os.close(fd)


def append_json_line(log_file: Path, entry: dict[str, Any]) -> None:
    """Append one complete UTF-8 JSONL record, serialised against other writers."""
    payload = (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8")
    log_file.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(lock_file_for(log_file)):
        fd = os.open(log_file, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o666)
        try:
            written = os.write(fd, payload)
            if written != len(payload):
                raise OSError("incomplete AI log record write")
        finally:
            os.close(fd)


def read_json(path: Path, default: Any) -> Any:
    """Read a small JSON side file, returning ``default`` on any problem."""
    try:
        raw = path.read_bytes()
    except OSError:
        return default
    if not raw.strip():
        return default
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return default


def write_json_atomic(path: Path, data: Any) -> None:
    """Replace a small JSON side file atomically so readers never see a partial write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    payload = (json.dumps(data, ensure_ascii=False) + "\n").encode("utf-8")
    temporary.write_bytes(payload)
    os.replace(temporary, path)
