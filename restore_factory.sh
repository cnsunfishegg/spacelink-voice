#!/usr/bin/env bash
set -euo pipefail
# Restore original factory app (trae_card v1.0.3) onto 4C:11:AE:2F:82:A4
# Leaves protected nvs (0x9000) and cardid (0x356000) completely untouched.
source /home/eggo/Documents/ChatGPT/spacelink/Spacelink/tools/activate.sh
PORT="${1:-/dev/ttyACM0}"
BACKUP="/home/eggo/Documents/ChatGPT/spacelink/backups/4C11AE2F82A4/factory.bin"
echo "Restoring $BACKUP to $PORT @ 0x10000..."
python -m esptool --chip esp32c3 -p "$PORT" -b 921600 --after hard_reset write_flash 0x10000 "$BACKUP"
echo "Factory firmware restored!"
