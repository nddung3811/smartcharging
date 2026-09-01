#!/usr/bin/env python3
"""
Shared AI hook logger — works with Claude Code, Gemini CLI, Codex, Cursor, Copilot.
Reads JSON from stdin, normalizes to common format, appends to .ai-log/session.jsonl
"""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ai_log_io import append_json_line, file_lock, lock_file_for, read_json, write_json_atomic

VN_TZ = timezone(timedelta(hours=7))

# Transcripts grow without bound; the model that produced the current turn is in
# the last assistant message, so only the tail is read.
TRANSCRIPT_TAIL_BYTES = 256 * 1024
PROMPT_CACHE_NAME = "prompt-cache.json"
PROMPT_CACHE_LIMIT = 20


def git(cmd):
    try:
        return subprocess.check_output(cmd, shell=True, text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return ""


def detect_tool(data: dict) -> str:
    """Detect which AI tool sent this hook event.

    Priority:
      1. --tool=NAME CLI argument (cross-platform: works in cmd.exe, PowerShell, bash)
      2. AI_TOOL_NAME env var (legacy, bash-only when set inline)
      3. Heuristics from payload shape
    """
    for arg in sys.argv[1:]:
        if arg.startswith("--tool="):
            return arg.split("=", 1)[1].lower()
    tool_env = os.environ.get("AI_TOOL_NAME", "").lower()
    if tool_env:
        return tool_env
    # Heuristics
    if "turn_id" in data:
        return "codex"
    if data.get("hook_event_name", "").startswith(("Before", "After", "Session", "Pre", "Notification")):
        return "gemini"
    if data.get("hook_event_name", "")[0:1].islower():
        # camelCase event names → Cursor or Copilot
        if "workspace_roots" in data:
            return "cursor"
        if "toolName" in data:
            return "copilot"
    # `transcript_path` is checked after `hook_event_name`: Claude Code sends both,
    # so testing it first would file every unflagged Claude event under codex.
    if "hook_event_name" in data:
        return "claude"
    if "transcript_path" in data:
        return "codex"
    return "unknown"


def normalize(data: dict, tool: str) -> dict | None:
    """Normalize tool-specific payload to common log entry."""
    event = data.get("hook_event_name") or data.get("event", "")
    ts = datetime.now(VN_TZ).isoformat()

    # Resolve repo from git origin. When cwd is not a git working tree (or
    # origin isn't set), skip the event entirely — these entries can't be
    # tied back to a team on the server and would just clutter the pending
    # queue forever.
    origin = git("git remote get-url origin")
    if not origin:
        return None
    repo = origin.rstrip("/").split("/")[-1]
    if repo.endswith(".git"):
        repo = repo[:-4]

    base = {
        "ts": ts,
        "tool": tool,
        "event": event,
        "session_id": (data.get("session_id") or data.get("conversation_id") or data.get("generation_id") or ""),
        "model": data.get("model", ""),
        "repo": repo,
        "branch": git("git rev-parse --abbrev-ref HEAD"),
        "commit": git("git rev-parse --short HEAD"),
        "student": git("git config user.email"),
    }

    if tool == "claude":
        prompt = ""
        prompt_origin = ""
        # UserPromptSubmit: prompt is at top level
        if event == "UserPromptSubmit":
            prompt = data.get("prompt", "")[:1000]
            prompt_origin = "event" if prompt else ""
        # PostToolUse: extract from tool_input
        elif isinstance(data.get("tool_input"), dict):
            prompt = data["tool_input"].get("prompt") or data["tool_input"].get("content") or ""
            # Text handed to a tool (a Task prompt, a Write body) is worth keeping in
            # the record, but it is not what the user typed — so it is marked as such
            # and never enters the per-session prompt cache.
            prompt_origin = "tool_input" if prompt else ""
        base.update(
            {
                "prompt": prompt,
                "prompt_origin": prompt_origin,
                "tool_name": data.get("tool_name", ""),
                "tool_input": data.get("tool_input") if event != "UserPromptSubmit" else None,
                "tool_response": str(data.get("tool_response", ""))[:500],
                "transcript_path": data.get("transcript_path", ""),
            }
        )

    elif tool == "gemini":
        if event == "BeforeAgent":
            prompt = data.get("prompt", "")[:1000]
            base.update({"prompt": prompt})
        else:
            req = data.get("request", {})
            contents = req.get("contents", [])
            prompt = ""
            for c in reversed(contents):
                for part in c.get("parts", []):
                    if part.get("text"):
                        prompt = part["text"][:1000]
                        break
                if prompt:
                    break
            resp = data.get("response", {})
            answer = ""
            try:
                answer = resp["candidates"][0]["content"]["parts"][0]["text"][:500]
            except Exception:
                pass
            base.update({"prompt": prompt, "response_summary": answer})

    elif tool == "codex":
        base.update(
            {
                "prompt": data.get("prompt", "")[:1000],
                "turn_id": data.get("turn_id", ""),
                "transcript_path": data.get("transcript_path", ""),
            }
        )

    elif tool == "cursor":
        base.update(
            {
                "prompt": data.get("prompt", "")[:1000],
                "files_context": data.get("attachments", []),
            }
        )

    elif tool == "copilot":
        base.update(
            {
                "prompt": data.get("prompt", "")[:1000],
                "tool_name": data.get("toolName", ""),
                "tool_args": data.get("toolArgs"),
            }
        )

    # Skip only true noise: no prompt AND no tool-specific payload (tool_input,
    # response_summary, tool_response, tool_args, files_context). Previously
    # this only checked `prompt`, which dropped Claude Bash/Edit events (their
    # tool_input has `command` / `file_path`, not `prompt` or `content`) and
    # any Gemini/Cursor/Copilot turn that carried context but no plain prompt.
    # The decision is made before the prompt carry-over in main() so that
    # backfilling a cached prompt never changes how much gets logged.
    payload_keys = ("prompt", "tool_input", "response_summary", "tool_response", "tool_args", "files_context")
    lifecycle_events = ("Stop", "stop", "SessionEnd", "sessionEnd", "AfterModel")
    has_payload = any(base.get(key) for key in payload_keys)
    if not has_payload and event not in lifecycle_events:
        return None

    # Claude Code hook payloads carry no `model` field, but the transcript does.
    if not base["model"]:
        base["model"] = _model_from_transcript(data.get("transcript_path", ""))
    if not base.get("prompt_origin"):
        base["prompt_origin"] = "event" if base.get("prompt") else ""

    return base


def _model_from_transcript(transcript_path: str) -> str:
    """Read the model of the most recent assistant message in a JSONL transcript."""
    if not transcript_path:
        return ""
    try:
        with open(transcript_path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - TRANSCRIPT_TAIL_BYTES))
            tail = handle.read()
    except OSError:
        return ""

    # Iterating from the end means a partial first line (the tail can start
    # mid-record) is only reached after every complete line has been tried.
    for raw_line in reversed(tail.split(b"\n")):
        line = raw_line.strip()
        if not line:
            continue
        try:
            record = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(record, dict):
            continue
        message = record.get("message")
        model = message.get("model") if isinstance(message, dict) else None
        model = model or record.get("model")
        if isinstance(model, str) and model and model != "<synthetic>":
            return model
    return ""


def _apply_prompt_carry_over(log_dir: Path, entry: dict) -> None:
    """Give tool/lifecycle events the prompt of the turn they belong to.

    Only `UserPromptSubmit` (or the equivalent first event of a turn) carries the
    user's prompt; PostToolUse and Stop events would otherwise be logged with an
    empty `prompt`. The prompt of the latest turn is cached per session and
    backfilled into the following events of that same session.
    """
    cache_file = log_dir / PROMPT_CACHE_NAME
    key = entry.get("session_id") or "__global__"
    with file_lock(lock_file_for(cache_file)):
        raw_cache = read_json(cache_file, {})
        cache = {}
        if isinstance(raw_cache, dict):
            cache = {k: v for k, v in raw_cache.items() if isinstance(v, dict) and v.get("prompt")}

        if entry.get("prompt"):
            if entry.get("prompt_origin") != "event":
                # Tool-supplied text: keep it on this record, never cache it as the turn's prompt.
                return
            cache[key] = {"prompt": entry["prompt"], "ts": entry.get("ts", "")}
            if len(cache) > PROMPT_CACHE_LIMIT:
                oldest = sorted(cache, key=lambda name: str(cache[name].get("ts", "")))
                for stale in oldest[: len(cache) - PROMPT_CACHE_LIMIT]:
                    cache.pop(stale, None)
            write_json_atomic(cache_file, cache)
            return

        cached_prompt = cache.get(key, {}).get("prompt", "")
        if cached_prompt:
            entry["prompt"] = cached_prompt
            entry["prompt_origin"] = "session_cache"


def main():
    # Read stdin as UTF-8 explicitly. On Windows, sys.stdin defaults to the
    # system code page (e.g. cp1252), which corrupts non-Latin1 prompts
    # (Vietnamese, CJK, emoji) into mojibake. The hook payload is always UTF-8.
    try:
        raw = sys.stdin.buffer.read().decode("utf-8").strip()
    except UnicodeDecodeError:
        print("[ai-log] Invalid UTF-8 hook payload — event not logged.", file=sys.stderr)
        sys.exit(0)
    if not raw:
        sys.exit(0)

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        sys.exit(0)

    tool = detect_tool(data)
    entry = normalize(data, tool)
    if not entry:
        sys.exit(0)

    log_dir = Path(os.environ.get("AI_LOG_DIR", ".ai-log"))
    log_dir.mkdir(exist_ok=True)
    log_file = log_dir / "session.jsonl"

    _apply_prompt_carry_over(log_dir, entry)
    append_json_line(log_file, entry)

    # Output valid JSON (required by some tools like Gemini)
    print(json.dumps({"status": "logged"}))


if __name__ == "__main__":
    main()
