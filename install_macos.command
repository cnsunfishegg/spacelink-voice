#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "============================================================"
echo "  Spacelink Voice v6.0 - macOS Launcher (Codex/Antigravity)"
echo "============================================================"

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] python3 not found. Install via Homebrew (brew install python) or python.org."
  read -r -p "Press Enter to exit..."
  exit 1
fi

if [[ ! -x "host/.venv/bin/python" ]]; then
  echo "[1/2] Creating virtual environment and installing dependencies..."
  python3 -m venv host/.venv
  host/.venv/bin/python -m pip install --upgrade pip
  host/.venv/bin/python -m pip install -r host/requirements.txt
fi

echo ""
echo "[TIP] On macOS, grant Terminal/iTerm Accessibility permission ONCE:"
echo "      System Settings -> Privacy & Security -> Accessibility -> enable Terminal"
echo "      (Needed so Spacelink can Cmd+V paste & press Return into Codex / apps.)"
echo ""
echo "[2/2] Starting Spacelink Voice Daemon..."
exec host/.venv/bin/python host/voice_daemon.py
