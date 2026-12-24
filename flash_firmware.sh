#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SDK_DIR="${SPACELINK_SDK_DIR:-$ROOT/../Spacelink}"
if [[ -f "$SDK_DIR/tools/activate.sh" ]]; then
  source "$SDK_DIR/tools/activate.sh"
fi

INIT_OTA=0
PORT="/dev/ttyACM0"
for arg in "$@"; do
  if [[ "$arg" == "--init-ota" ]]; then
    INIT_OTA=1
  else
    PORT="$arg"
  fi
done

systemctl --user stop spacelink-voice.service || true
sleep 0.4

if [[ "$INIT_OTA" -eq 1 ]]; then
  echo "=== One-time Dual-Slot OTA Migration (nvs@0x9000 & cardid@0x356000 untouched!) ==="
  python -m esptool --chip esp32c3 -p "$PORT" -b 921600 --after hard_reset write_flash \
    0x0 "$ROOT/firmware/build/bootloader/bootloader.bin" \
    0x8000 "$ROOT/firmware/build/partition_table/partition-table.bin" \
    0x310000 "$ROOT/firmware/build/ota_data_initial.bin" \
    0x10000 "$ROOT/firmware/build/spacelink_voice.bin"
else
  # Legacy single-slot flash at 0x10000 (or prefer ./ota_upgrade.sh wirelessly!)
  python -m esptool --chip esp32c3 -p "$PORT" -b 921600 --after hard_reset write_flash \
    0x10000 "$ROOT/firmware/build/spacelink_voice.bin"
fi

sleep 1.5
systemctl --user start spacelink-voice.service
echo "Flashed and restarted spacelink-voice.service!"
