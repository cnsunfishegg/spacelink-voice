#!/usr/bin/env bash
# Keep this Linux laptop awake and screen unlocked while you're away with Spacelink.
# Press Ctrl+C when you return to restore normal power behavior.
set -euo pipefail
export DISPLAY="${DISPLAY:-:0.0}"
xset s off -dpms 2>/dev/null || true
echo "[Spacelink] Laptop keep-awake active (screensaver & DPMS disabled, suspend inhibited)."
echo "[Spacelink] Leave Antigravity chat focused on screen. Press Ctrl+C when you get back."
exec systemd-inhibit --what=idle:sleep:handle-lid-switch --who="Spacelink Remote Voice" --why="Serving remote Spacelink voice control" sleep infinity
