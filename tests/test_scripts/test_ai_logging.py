import json
import os
import subprocess
import sys
import threading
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


def test_submit_log_quarantines_invalid_utf8_and_submits_valid_entries(tmp_path: Path) -> None:
    valid_entry = {"entry_id": "valid-001", "prompt": "hợp lệ"}
    malformed_line = b'{"entry_id":"corrupt-001","prompt":"m\xbb\x83t byte"}\n'
    (tmp_path / "session.jsonl").write_bytes(
        json.dumps(valid_entry, ensure_ascii=False).encode("utf-8") + b"\n" + malformed_line
    )
    _SubmissionHandler.payloads = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _SubmissionHandler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        environment = os.environ | {
            "AI_LOG_DIR": str(tmp_path),
            "AI_LOG_SERVER": f"http://127.0.0.1:{server.server_port}/logs",
        }
        result = _run_script(SUBMIT_LOG, environment)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()

    assert result.returncode == 0
    assert _SubmissionHandler.payloads == [{"entries": [valid_entry]}]
    quarantine_files = list((tmp_path / "quarantine").glob("malformed.*.jsonl"))
    assert len(quarantine_files) == 1
    assert quarantine_files[0].read_bytes() == malformed_line
