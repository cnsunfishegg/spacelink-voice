#!/usr/bin/env bash
# One-command wireless OTA upgrade (works over LAN Wi-Fi OR remote VPS tunnel!)
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PREFER="${1:-auto}"

source /home/eggo/Documents/ChatGPT/spacelink/Spacelink/tools/activate.sh
(cd "$ROOT/firmware" && idf.py build)
"$ROOT/host/.venv/bin/python" "$ROOT/host/ota_push.py" --prefer "$PREFER" "$ROOT/firmware/build/spacelink_voice.bin"
