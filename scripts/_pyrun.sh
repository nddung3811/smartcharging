#!/usr/bin/env bash
# Cross-platform Python launcher for AI log hooks.
# Prefers the repository virtual environment, then tries Python on PATH; on
# Windows, falls back to common install locations because Git Bash launched by
# some hooks gets a stripped PATH that omits the Windows Python directory.
# Designed to be sourced or called as: bash scripts/_pyrun.sh <script> [args...]
#
# Exits 0 silently if no Python is found — hooks must never block the AI tool.
set -u

PY=()

if [ -x ".venv/Scripts/python.exe" ] && ".venv/Scripts/python.exe" -V >/dev/null 2>&1; then
  PY=(".venv/Scripts/python.exe")
elif [ -x ".venv/bin/python" ] && ".venv/bin/python" -V >/dev/null 2>&1; then
  PY=(".venv/bin/python")
elif command -v python3 >/dev/null 2>&1 && python3 -V >/dev/null 2>&1; then
  PY=(python3)
elif command -v python >/dev/null 2>&1 && python -V >/dev/null 2>&1; then
  PY=(python)
elif command -v py >/dev/null 2>&1 && py -3 -V >/dev/null 2>&1; then
  PY=(py -3)
else
  # PATH lookup failed — probe standard Windows install locations.
  shopt -s nullglob 2>/dev/null || true
  for cand in \
    /c/Users/*/AppData/Local/Programs/Python/Python*/python.exe \
    "/c/Program Files/Python"*/python.exe \
    "/c/Program Files (x86)/Python"*/python.exe \
    /c/Python*/python.exe; do
    if [ -x "$cand" ] && "$cand" -V >/dev/null 2>&1; then
      PY=("$cand")
      break
    fi
  done
  shopt -u nullglob 2>/dev/null || true
  [ ${#PY[@]} -gt 0 ] || exit 0
fi

exec "${PY[@]}" "$@"
