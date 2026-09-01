#!/usr/bin/env python3
"""
Submit .ai-log/session.jsonl to grading server.
Called by git pre-push hook or manually.

After a successful submit, the live log is rotated:
  - Moved into .ai-log/archive/YYYY-MM-DD.jsonl (appended, never overwritten)
  - The live session.jsonl is recreated empty by the next hook write

If the POST fails, the pending file is restored so nothing is lost.
Pending files orphaned by an earlier interrupted run are picked up again on the
next submit, oldest first, so their entries are never stranded.
"""

import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from ai_log_io import file_lock, lock_file_for

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

SERVER_URL = os.environ.get("AI_LOG_SERVER", "")
API_KEY = os.environ.get("AI_LOG_API_KEY", "")
LOG_DIR = Path(os.environ.get("AI_LOG_DIR", ".ai-log"))
LOG_FILE = LOG_DIR / "session.jsonl"
ARCHIVE_DIR = LOG_DIR / "archive"
QUARANTINE_DIR = LOG_DIR / "quarantine"
PENDING_GLOB = "session.pending.*.jsonl"

# Match server-side MAX_BATCH_ENTRIES so we never get a 422.
# If the local file has more than this, we submit the oldest BATCH_LIMIT
# and leave the rest for the next push.
BATCH_LIMIT = 500


def _pending_sort_key(pending: Path) -> tuple[int, str]:
    """Order pending files oldest first by the epoch stamp in their name."""
    parts = pending.name.split(".")
    stamp = parts[2] if len(parts) > 3 else ""
    return (int(stamp) if stamp.isdigit() else 0, pending.name)


def _collect_pending() -> list[Path]:
    """Pending files left behind by an earlier interrupted run.

    A run that was killed between the rename and the archive left its
    `session.pending.<epoch>.jsonl` on disk. Earlier versions only ever looked
    at LOG_FILE, so those entries became unreachable and were never submitted.
    """
    return sorted(LOG_DIR.glob(PENDING_GLOB), key=_pending_sort_key)


def _archive(pending: Path) -> None:
    """Append pending file to today's archive. Never overwrites existing data."""
    if not pending.exists() or pending.stat().st_size == 0:
        return
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    archive_file = ARCHIVE_DIR / f"{today}.jsonl"
    with open(pending, "rb") as src, open(archive_file, "ab") as dst:
        shutil.copyfileobj(src, dst)


def _restore_pending(pendings: list[Path]) -> None:
    """Failure path: put every pending file back at LOG_FILE so the next push retries.
    If a hook wrote new entries to LOG_FILE in the meantime, prepend the pendings."""
    pendings = [pending for pending in pendings if pending.exists()]
    if not pendings:
        return
    tmp = LOG_FILE.with_suffix(".merge.jsonl")
    with open(tmp, "wb") as out:
        # Pending files (older, oldest first) + LOG_FILE (newer) → LOG_FILE
        for pending in pendings:
            with open(pending, "rb") as source:
                shutil.copyfileobj(source, out)
        if LOG_FILE.exists():
            with open(LOG_FILE, "rb") as source:
                shutil.copyfileobj(source, out)
    os.replace(tmp, LOG_FILE)
    for pending in pendings:
        pending.unlink()


def _quarantine(lines: list[bytes]) -> None:
    """Preserve malformed raw JSONL records outside the submission queue."""
    if not lines:
        return
    QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"malformed.{int(time.time() * 1000)}.jsonl"
    with open(QUARANTINE_DIR / filename, "xb") as output:
        output.writelines(lines)


def _rotate_live_log() -> list[Path]:
    """Take ownership of everything waiting to be submitted, oldest batch first.

    The lock is shared with the hook writers, so no append can land halfway
    through the rename: writes that arrive after it go to a fresh LOG_FILE.
    """
    with file_lock(lock_file_for(LOG_FILE)):
        pending_files = _collect_pending()
        if not LOG_FILE.exists() or LOG_FILE.stat().st_size == 0:
            return pending_files
        stamp = int(time.time())
        pending = LOG_FILE.with_name(f"session.pending.{stamp}.jsonl")
        while pending.exists():
            stamp += 1
            pending = LOG_FILE.with_name(f"session.pending.{stamp}.jsonl")
        try:
            LOG_FILE.rename(pending)
        except FileNotFoundError:
            return pending_files
        pending_files.append(pending)
        return pending_files


def main():
    if not SERVER_URL:
        print("[ai-log] AI_LOG_SERVER not set — skipping submission.", file=sys.stderr)
        sys.exit(0)

    pending_files = _rotate_live_log()
    if not pending_files:
        print("[ai-log] No logs to submit.", file=sys.stderr)
        sys.exit(0)
    recovered = len(pending_files) - 1
    if recovered > 0:
        print(f"[ai-log] Recovered {recovered} pending file(s) from an earlier run.", file=sys.stderr)

    entries = []
    leftover_lines: list[bytes] = []
    malformed_lines: list[bytes] = []
    for pending in pending_files:
        with open(pending, "rb") as f:
            for raw_line in f:
                if not raw_line.strip():
                    continue
                try:
                    line = raw_line.decode("utf-8")
                    entry = json.loads(line)
                except (UnicodeDecodeError, json.JSONDecodeError):
                    malformed_lines.append(raw_line)
                    continue
                if len(entries) >= BATCH_LIMIT:
                    leftover_lines.append(raw_line)
                    continue
                entries.append(entry)

    if not entries:
        # Preserve invalid bytes for manual retry/quarantine; do not decode or drop them.
        _quarantine(malformed_lines)
        for pending in pending_files:
            _archive(pending)
            pending.unlink()
        print("[ai-log] No valid entries to submit.", file=sys.stderr)
        sys.exit(0)

    payload = json.dumps({"entries": entries}, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if API_KEY:
        headers["Authorization"] = f"Bearer {API_KEY}"
    req = urllib.request.Request(
        SERVER_URL,
        data=payload,
        headers=headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            print(f"[ai-log] Submitted {len(entries)} entries → {resp.status}", file=sys.stderr)
    except urllib.error.URLError as e:
        # Failure: restore every pending file (including leftover) for next push.
        with file_lock(lock_file_for(LOG_FILE)):
            _restore_pending(pending_files)
        print(f"[ai-log] Submit failed: {e} — logs kept locally.", file=sys.stderr)
        sys.exit(0)  # Don't block push on server error

    # Success: archive the submitted batch, then handle any leftover.
    for pending in pending_files:
        _archive(pending)
        pending.unlink()
    _quarantine(malformed_lines)

    if leftover_lines:
        # More than BATCH_LIMIT entries existed; put the rest back so the
        # next push picks them up.
        with file_lock(lock_file_for(LOG_FILE)):
            with open(LOG_FILE, "ab") as f:
                f.writelines(leftover_lines)
        print(
            f"[ai-log] {len(leftover_lines)} entries deferred to next push.",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
