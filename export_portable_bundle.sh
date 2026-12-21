#!/usr/bin/env bash
# Package a portable cross-platform zip for Windows, macOS, and Linux computers.
# Pass --include-token to bundle your private ~/.config/spacelink-voice/auth_token
# so the other computer pairs with your existing Spacelink card with zero setup.
# (Keep the zip private if --include-token is used!)
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
OUT="${ROOT}/spacelink-voice-portable.zip"
INCLUDE_TOKEN=0
for arg in "$@"; do
  [[ "$arg" == "--include-token" ]] && INCLUDE_TOKEN=1
done

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
PKG="$STAGE/spacelink-voice"
mkdir -p "$PKG/host"

cp "$ROOT/host/voice_daemon.py" \
   "$ROOT/host/asr_engine.py" \
   "$ROOT/host/agent_watcher.py" \
   "$ROOT/host/platform_io.py" \
   "$ROOT/host/reply_renderer.py" \
   "$ROOT/host/tts_streamer.py" \
   "$ROOT/host/ota_push.py" \
   "$ROOT/host/requirements.txt" \
   "$PKG/host/"

cp "$ROOT/install_windows.bat" \
   "$ROOT/install_macos.command" \
   "$ROOT/install_linux.sh" \
   "$PKG/"
chmod +x "$PKG/install_macos.command" "$PKG/install_linux.sh"

if [[ "$INCLUDE_TOKEN" -eq 1 && -f "$HOME/.config/spacelink-voice/auth_token" ]]; then
  cp "$HOME/.config/spacelink-voice/auth_token" "$PKG/auth_token"
  chmod 600 "$PKG/auth_token"
fi

rm -f "$OUT"
(cd "$STAGE" && python3 -c '
import os, sys, zipfile
root = sys.argv[1]
out = sys.argv[2]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
    for dirpath, _, filenames in os.walk(root):
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, os.path.dirname(root))
            zf.write(full, rel)
' "$PKG" "$OUT")

chmod 600 "$OUT"
echo "Created portable package: $OUT ($(du -h "$OUT" | cut -f1))"
