import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LOG_HOOK = REPO_ROOT / "scripts" / "log_hook.py"
SUBMIT_LOG = REPO_ROOT / "scripts" / "submit_log.py"


class _SubmissionHandler(BaseHTTPRequestHandler):
    payloads: list[dict] = []

    def do_POST(self) -> None:  # noqa: N802
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.__class__.payloads.append(json.loads(body.decode("utf-8")))
        self.send_response(200)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        del format, args


@contextmanager
def _submission_server() -> Iterator[str]:
    """Run a throwaway endpoint and yield its URL; resets captured payloads."""
    _SubmissionHandler.payloads = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _SubmissionHandler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/logs"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def _run_script(
    script: Path, environment: dict[str, str], input_bytes: bytes = b""
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, str(script)],
        cwd=REPO_ROOT,
        input=input_bytes,
        env=environment,
        capture_output=True,
        check=False,
    )


def _read_entries(log_file: Path) -> list[dict]:
    lines = [line for line in log_file.read_bytes().split(b"\n") if line.strip()]
    return [json.loads(line.decode("utf-8")) for line in lines]


def _payload_bytes(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def test_log_hook_writes_strict_utf8_jsonl(tmp_path: Path) -> None:
    environment = os.environ | {"AI_LOG_DIR": str(tmp_path)}
    prompt = "Tiếng Việt 🚗 充电"
    payload = {
        "hook_event_name": "UserPromptSubmit",
        "prompt": prompt,
    }

    result = _run_script(LOG_HOOK, environment, json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    assert result.returncode == 0
    log_bytes = (tmp_path / "session.jsonl").read_bytes()
    entry = json.loads(log_bytes.decode("utf-8"))
    assert entry["prompt"] == prompt


def test_log_hook_ignores_invalid_utf8_stdin_without_writing_a_record(tmp_path: Path) -> None:
    environment = os.environ | {"AI_LOG_DIR": str(tmp_path)}

    result = _run_script(LOG_HOOK, environment, b'{"prompt":"\xbb\x83"}')

    assert result.returncode == 0
    assert not (tmp_path / "session.jsonl").exists()


def test_log_hook_reads_the_claude_model_from_the_transcript(tmp_path: Path) -> None:
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_text(
        "\n".join(
            [
                json.dumps({"type": "user", "message": {"role": "user", "content": "chào"}}),
                json.dumps({"type": "assistant", "message": {"role": "assistant", "model": "claude-opus-5-thinking"}}),
                json.dumps({"type": "assistant", "message": {"role": "assistant", "model": "<synthetic>"}}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    environment = os.environ | {"AI_LOG_DIR": str(tmp_path)}
    payload = {
        "hook_event_name": "PostToolUse",
        "session_id": "session-model",
        "transcript_path": str(transcript),
        "tool_name": "Bash",
        "tool_input": {"command": "ls"},
    }

    result = _run_script(LOG_HOOK, environment, _payload_bytes(payload))

    assert result.returncode == 0
    entry = _read_entries(tmp_path / "session.jsonl")[0]
    assert entry["tool"] == "claude"
    assert entry["model"] == "claude-opus-5-thinking"
    assert entry["transcript_path"] == str(transcript)


def test_log_hook_carries_the_turn_prompt_into_later_tool_events(tmp_path: Path) -> None:
    environment = os.environ | {"AI_LOG_DIR": str(tmp_path)}
    prompt = "Sửa lỗi log 🚗"
    submit = {"hook_event_name": "UserPromptSubmit", "session_id": "session-carry", "prompt": prompt}
    tool_use = {
        "hook_event_name": "PostToolUse",
        "session_id": "session-carry",
        "tool_name": "Bash",
        "tool_input": {"command": "pytest -q"},
    }
    stop = {"hook_event_name": "Stop", "session_id": "session-carry"}
    other_session = {
        "hook_event_name": "PostToolUse",
        "session_id": "session-other",
        "tool_name": "Bash",
        "tool_input": {"command": "ls"},
    }

    for payload in (submit, tool_use, stop, other_session):
        assert _run_script(LOG_HOOK, environment, _payload_bytes(payload)).returncode == 0

    entries = _read_entries(tmp_path / "session.jsonl")
    assert [entry["event"] for entry in entries] == ["UserPromptSubmit", "PostToolUse", "Stop", "PostToolUse"]
    assert [entry["prompt"] for entry in entries] == [prompt, prompt, prompt, ""]
    assert [entry["prompt_origin"] for entry in entries] == ["event", "session_cache", "session_cache", ""]


def test_log_hook_never_caches_tool_supplied_text_as_the_turn_prompt(tmp_path: Path) -> None:
    environment = os.environ | {"AI_LOG_DIR": str(tmp_path)}
    prompt = "Yêu cầu thật của người dùng"
    submit = {"hook_event_name": "UserPromptSubmit", "session_id": "session-write", "prompt": prompt}
    write_tool = {
        "hook_event_name": "PostToolUse",
        "session_id": "session-write",
        "tool_name": "Write",
        "tool_input": {"file_path": "notes.md", "content": "nội dung file, không phải prompt"},
    }
    stop = {"hook_event_name": "Stop", "session_id": "session-write"}

    for payload in (submit, write_tool, stop):
        assert _run_script(LOG_HOOK, environment, _payload_bytes(payload)).returncode == 0

    entries = _read_entries(tmp_path / "session.jsonl")
    assert entries[1]["prompt_origin"] == "tool_input"
    assert entries[1]["prompt"] == "nội dung file, không phải prompt"
    # The Write body must not have replaced the user's prompt for the rest of the turn.
    assert entries[2]["prompt"] == prompt
    assert entries[2]["prompt_origin"] == "session_cache"


def test_log_hook_still_skips_noise_events_when_a_prompt_is_cached(tmp_path: Path) -> None:
    environment = os.environ | {"AI_LOG_DIR": str(tmp_path)}
    submit = {"hook_event_name": "UserPromptSubmit", "session_id": "session-noise", "prompt": "ghi nhớ"}
    noise = {"hook_event_name": "PostToolUse", "session_id": "session-noise", "tool_name": "Bash"}

    assert _run_script(LOG_HOOK, environment, _payload_bytes(submit)).returncode == 0
    assert _run_script(LOG_HOOK, environment, _payload_bytes(noise)).returncode == 0

    entries = _read_entries(tmp_path / "session.jsonl")
    assert [entry["event"] for entry in entries] == ["UserPromptSubmit"]


def test_concurrent_hook_writes_produce_only_complete_jsonl_lines(tmp_path: Path) -> None:
    environment = os.environ | {"AI_LOG_DIR": str(tmp_path)}
    writer_count = 8
    payloads = [
        _payload_bytes(
            {
                "hook_event_name": "PostToolUse",
                "session_id": f"session-{index}",
                "tool_name": "Bash",
                # Large enough that a non-atomic append would split mid-record.
                "tool_input": {"command": f"{index}:" + "đầy 🚗" * 4000},
            }
        )
        for index in range(writer_count)
    ]
    processes = [
        subprocess.Popen(
            [sys.executable, str(LOG_HOOK)],
            cwd=REPO_ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=environment,
        )
        for _ in range(writer_count)
    ]
    for process, payload in zip(processes, payloads, strict=True):
        assert process.stdin is not None
        process.stdin.write(payload)
        process.stdin.close()
    for process in processes:
        assert process.wait(timeout=60) == 0

    entries = _read_entries(tmp_path / "session.jsonl")
    assert sorted(entry["session_id"] for entry in entries) == [f"session-{index}" for index in range(writer_count)]


def test_submit_log_quarantines_invalid_utf8_and_submits_valid_entries(tmp_path: Path) -> None:
    valid_entry = {"entry_id": "valid-001", "prompt": "hợp lệ"}
    malformed_line = b'{"entry_id":"corrupt-001","prompt":"m\xbb\x83t byte"}\n'
    (tmp_path / "session.jsonl").write_bytes(
        json.dumps(valid_entry, ensure_ascii=False).encode("utf-8") + b"\n" + malformed_line
    )
    with _submission_server() as server_url:
        environment = os.environ | {"AI_LOG_DIR": str(tmp_path), "AI_LOG_SERVER": server_url}
        result = _run_script(SUBMIT_LOG, environment)

    assert result.returncode == 0
    assert _SubmissionHandler.payloads == [{"entries": [valid_entry]}]
    quarantine_files = list((tmp_path / "quarantine").glob("malformed.*.jsonl"))
    assert len(quarantine_files) == 1
    assert quarantine_files[0].read_bytes() == malformed_line


def test_submit_log_recovers_pending_files_orphaned_by_an_earlier_run(tmp_path: Path) -> None:
    orphan_entry = {"entry_id": "orphan-001", "prompt": "prompt bị mắc kẹt"}
    newer_orphan_entry = {"entry_id": "orphan-002", "prompt": "prompt mắc kẹt sau"}
    live_entry = {"entry_id": "live-001", "prompt": "prompt hiện tại"}
    for name, entry in (
        ("session.pending.100.jsonl", orphan_entry),
        ("session.pending.1000.jsonl", newer_orphan_entry),
        ("session.jsonl", live_entry),
    ):
        (tmp_path / name).write_bytes(json.dumps(entry, ensure_ascii=False).encode("utf-8") + b"\n")

    with _submission_server() as server_url:
        environment = os.environ | {"AI_LOG_DIR": str(tmp_path), "AI_LOG_SERVER": server_url}
        result = _run_script(SUBMIT_LOG, environment)

    assert result.returncode == 0
    assert _SubmissionHandler.payloads == [{"entries": [orphan_entry, newer_orphan_entry, live_entry]}]
    assert list(tmp_path.glob("session.pending.*.jsonl")) == []
    archived = _read_entries(next((tmp_path / "archive").glob("*.jsonl")))
    assert archived == [orphan_entry, newer_orphan_entry, live_entry]


def test_submit_log_restores_every_pending_file_when_the_server_is_unreachable(tmp_path: Path) -> None:
    orphan_entry = {"entry_id": "orphan-001", "prompt": "mắc kẹt"}
    live_entry = {"entry_id": "live-001", "prompt": "hiện tại"}
    for name, entry in (("session.pending.100.jsonl", orphan_entry), ("session.jsonl", live_entry)):
        (tmp_path / name).write_bytes(json.dumps(entry, ensure_ascii=False).encode("utf-8") + b"\n")
    environment = os.environ | {
        "AI_LOG_DIR": str(tmp_path),
        # Port 1 on loopback refuses the connection, so the POST raises URLError.
        "AI_LOG_SERVER": "http://127.0.0.1:1/logs",
    }

    result = _run_script(SUBMIT_LOG, environment)

    assert result.returncode == 0
    assert list(tmp_path.glob("session.pending.*.jsonl")) == []
    assert _read_entries(tmp_path / "session.jsonl") == [orphan_entry, live_entry]
