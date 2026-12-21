#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "============================================================"
echo "  Spacelink Voice v6.0 - Linux Installer (Codex/Antigravity)"
echo "============================================================"

if command -v apt-get >/dev/null 2>&1; then
  for pkg in xclip xdotool; do
    if ! command -v "$pkg" >/dev/null 2>&1; then
      echo "[INFO] Please install $pkg: sudo apt install -y xclip xdotool fonts-noto-cjk"
    fi
  done
fi

if [[ ! -x "host/.venv/bin/python" ]]; then
  if command -v uv >/dev/null 2>&1; then
    uv venv host/.venv
    uv pip install --python host/.venv/bin/python -r host/requirements.txt
  else
    python3 -m venv host/.venv
    host/.venv/bin/python -m pip install --upgrade pip
    host/.venv/bin/python -m pip install -r host/requirements.txt
  fi
fi

mkdir -p "$HOME/.config/spacelink-voice"
if [[ -f "./auth_token" && ! -f "$HOME/.config/spacelink-voice/auth_token" ]]; then
  cp ./auth_token "$HOME/.config/spacelink-voice/auth_token"
  chmod 600 "$HOME/.config/spacelink-voice/auth_token"
  echo "[OK] Installed auth_token into ~/.config/spacelink-voice/auth_token"
fi

echo "[OK] Starting Spacelink Voice Daemon..."
exec host/.venv/bin/python host/voice_daemon.py
