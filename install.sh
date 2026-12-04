#!/usr/bin/env bash
# naija-job-radar installer — Termux / Linux / macOS.
# Installs Python 3 if missing, creates .env, starts the server on
# 127.0.0.1:8080 in the background, and health-checks it.
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8080}"
PID_FILE=".naija-job-radar.pid"
LOG_FILE=".naija-job-radar.log"
FOREGROUND=0
START_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --foreground) FOREGROUND=1 ;;
    --start-only) START_ONLY=1 ;;
  esac
done

say() { printf '%s\n' "$*"; }

find_python() {
  if command -v python3 >/dev/null 2>&1; then echo "python3"; return 0; fi
  if command -v python >/dev/null 2>&1; then echo "python"; return 0; fi
  return 1
}

is_termux() {
  [ -n "${TERMUX_VERSION:-}" ] || [ -d /data/data/com.termux/files/usr ]
}

if [ "$START_ONLY" -eq 0 ]; then
  if ! PY="$(find_python)"; then
    if is_termux; then
      say "Installing Python via pkg (Termux)..."
      pkg update -y && pkg install -y python
    elif command -v apt-get >/dev/null 2>&1; then
      say "Installing Python via apt-get..."
      sudo apt-get update && sudo apt-get install -y python3
    elif command -v brew >/dev/null 2>&1; then
      say "Installing Python via Homebrew..."
      brew install python
    else
      say "Error: Python 3 not found. Install it first (macOS: xcode-select --install, or brew install python)."
      exit 1
    fi
    PY="$(find_python)"
  fi
else
  PY="$(find_python)" || { say "Error: Python 3 not found."; exit 1; }
fi

if [ ! -f .env ]; then
  cp .env.example .env
  say "Created .env from .env.example (no keys needed to browse jobs)."
fi

if [ "$FOREGROUND" -eq 1 ]; then
  say "Starting naija-job-radar in foreground on http://127.0.0.1:$PORT"
  exec "$PY" server.py
fi

# Stop any previous instance started by this script.
if [ -f "$PID_FILE" ]; then
  OLD_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "${OLD_PID:-}" ] && kill -0 "$OLD_PID" 2>/dev/null; then
    kill "$OLD_PID" 2>/dev/null || true
    sleep 1
  fi
  rm -f "$PID_FILE"
fi

say "Starting naija-job-radar on http://127.0.0.1:$PORT ..."
nohup "$PY" server.py >>"$LOG_FILE" 2>&1 &
echo $! >"$PID_FILE"

# Health check
for i in 1 2 3 4 5 6 7 8 9 10; do
  if command -v curl >/dev/null 2>&1; then
    if curl -fs "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1; then
      say "Server is up. Open http://127.0.0.1:$PORT in your browser."
      say "Then click 'Refresh listings' (or run: python3 fetch.py) to pull jobs."
      exit 0
    fi
  else
    sleep 1
    say "Server started (no curl available to health-check). Open http://127.0.0.1:$PORT"
    exit 0
  fi
  sleep 1
done

say "Server did not answer the health check. Last log lines:"
tail -n 20 "$LOG_FILE" 2>/dev/null || true
exit 1
