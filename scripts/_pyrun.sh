#!/usr/bin/env bash
# Cross-platform Python launcher for AI log hooks.
# Designed to be called as: bash scripts/_pyrun.sh <script> [args...]
#
# Exits 0 silently if no usable Python is found. Hooks must never block git
# operations or AI tools.
set -u

PY=()

try_python() {
  command -v "$1" >/dev/null 2>&1 || return 1
  "$@" -c "import sys" >/dev/null 2>&1 || return 1
  PY=("$@")
  return 0
}

try_python_path() {
  [ -x "$1" ] || return 1
  "$1" -c "import sys" >/dev/null 2>&1 || return 1
  PY=("$1")
  return 0
}

# Validate every candidate. On Windows, python/python3 can be Microsoft Store
# aliases that exist on PATH but only print "Python was not found".
if ! try_python python3 &&
   ! try_python python &&
   ! try_python py -3; then
  shopt -s nullglob 2>/dev/null || true
  for cand in \
    /c/Users/*/AppData/Local/Programs/Python/Python*/python.exe \
    "/c/Program Files/Python"*/python.exe \
    "/c/Program Files (x86)/Python"*/python.exe \
    /c/Python*/python.exe; do
    if try_python_path "$cand"; then
      break
    fi
  done
  shopt -u nullglob 2>/dev/null || true
fi

[ "${#PY[@]}" -gt 0 ] || exit 0
exec "${PY[@]}" "$@"
