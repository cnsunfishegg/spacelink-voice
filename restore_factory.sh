#!/usr/bin/env bash
set -euo pipefail
# Restore your original factory firmware backup onto a Spacelink / AI Passport (ESP32-C3).
# Leaves protected factory partitions nvs@0x9000 and cardid@0x356000 completely untouched.
# Usage: ./restore_factory.sh <factory_backup.bin> [serial_port]
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SDK_DIR="${SPACELINK_SDK_DIR:-$ROOT/../Spacelink}"
if [[ -f "$SDK_DIR/tools/activate.sh" ]]; then
  source "$SDK_DIR/tools/activate.sh"
fi

BACKUP="${1:-}"
PORT="${2:-/dev/ttyACM0}"
if [[ -z "$BACKUP" || ! -f "$BACKUP" ]]; then
  echo "Usage: $0 <path/to/factory.bin> [serial_port]"
  exit 1
fi

echo "Restoring $BACKUP to $PORT @ 0x10000..."
python -m esptool --chip esp32c3 -p "$PORT" -b 921600 --after hard_reset write_flash 0x10000 "$BACKUP"
echo "Factory firmware restored!"
