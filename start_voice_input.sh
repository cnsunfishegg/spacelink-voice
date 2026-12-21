#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export DISPLAY="${DISPLAY:-:0.0}"
exec "$ROOT/host/.venv/bin/python" "$ROOT/host/voice_daemon.py" "$@"
