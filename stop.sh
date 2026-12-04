#!/usr/bin/env bash
# Stop the naija-job-radar server started by install.sh.
set -uo pipefail
cd "$(dirname "$0")"
PID_FILE=".naija-job-radar.pid"
if [ -f "$PID_FILE" ]; then
  PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "${PID:-}" ] && kill -0 "$PID" 2>/dev/null; then
    kill "$PID" && echo "Stopped naija-job-radar (PID $PID)."
  else
    echo "No running server found for PID ${PID:-?}."
  fi
  rm -f "$PID_FILE"
else
  echo "No PID file — server is not running (or was started in foreground)."
fi
