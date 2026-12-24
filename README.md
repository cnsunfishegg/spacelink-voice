# Spacelink Voice v6.4

Turn your **FoloToy AI Passport / Spacelink (ESP32-C3, 8 MB Flash, no PSRAM)** into a pocket wireless bidirectional AI voice controller, headless agent trigger, and speech reader — working across **macOS, Linux, and Windows**, over USB, LAN Wi-Fi, or a remote multi-computer VPS router.

- **中文完整功能总结**: [FEATURES.md](FEATURES.md)
- **Architecture & Code Overview**: [CODEX_HANDOFF.md](CODEX_HANDOFF.md)
- **License**: [MIT](LICENSE)

---

## Highlights (v6.4)

### Pocket Hardware Firmware (`firmware/`, ESP-IDF 5.5 + LVGL 9.6)
- **Zero-Drop Voice Streaming Over High-RTT VPS**: 16 KB lwIP TCP windows + dual-task decoupled I2S capture & async 32 KB (1.024s) uplink ring buffer — 100% frame delivery even over mobile hotspots and cross-continent VPS tunnels.
- **4 Send Modes (Long-press `UP`)**:
  - **`REVIEW`** (yellow): inspect CJK draft on-screen before tapping `OK` to paste & send.
  - **`DIRECT`** (gray): instant voice-to-cursor paste without pressing Enter.
  - **`INSTANT`** (green): instant paste + Enter.
  - **`AI BG`** (purple): **Headless Background AI** — talk directly to `agy` / `codex` / `claude` silently in the background without opening windows, stealing focus, or touching the clipboard (ephemeral zero-persistence by default!).
- **Multi-User & Multi-Computer VPS Isolation (`vps/spacelink_router.py`)**: multiple people can safely share one VPS while each person's card can **only** reach their own computer(s) via unique per-user `auth_token` + isolated backend pools in `users.json` (plus double-checked host auth). Within your own pool, long-press `DOWN` switches between your PCs (`MAC` / `LNX` / `WIN`), showing explicit `VPS:<PC>-OFF` when sleeping.
- **Wireless Dual-Slot A/B OTA**: SHA-256 verified updates over Wi-Fi/VPS (`ota_0` ↔ `ota_1`) with automatic bootloader rollback, keeping factory `nvs@0x9000` and `cardid@0x356000` completely untouched.
- **Built-in Phone Wi-Fi Portal (`Spacelink-Setup`)**: double-click `DOWN` to configure Home Wi-Fi, Phone Hotspot, or Campus WPA2-Enterprise 802.1X (`eduroam`) directly from iPhone/Android, plus USB Plug-to-Share Wi-Fi.
- **Anti-Stutter Read-Aloud TTS**: 32 KB (2.05s) ring buffer + 320 ms pre-buffer priming + G.711 μ-law streaming; mid-playback Mute/Read-Aloud toggle anytime.

### Cross-Platform Host Suite (`host/`, macOS / Linux / Windows)
- **High-Accuracy Bilingual Offline ASR (`host/asr_engine.py`)**: `faster-whisper-small` (CTranslate2 int8, Silero VAD, 80 Hz HPF, smart AGC, bilingual ZH+EN prompt) with optional `whisper-turbo` and `sensevoice`.
- **Card-Only Reply Routing**: only pushes AI `THINK / WORK` progress, rendered CJK reply pages, and TTS back to the card for turns initiated **from the card** — typing on your computer keyboard keeps the card quiet.
- **Smart Foreground Detection**: skips `THINK` status when pasting into non-AI apps (WeChat, Browser, Notes, etc.), with 12s auto-clear and instant `UP`-button dismissal.
- **Headless Background AI Runner (`host/bg_ai.py`)**: supports **Antigravity (`agy`)**, **OpenAI Codex (`codex exec --ephemeral`)**, and **Claude Code (`claude -p --no-session-persistence`)** out of the box.

---

## Quick Start

### macOS (Codex / Antigravity / Claude)
```bash
git clone https://github.com/cnsunfishegg/spacelink-voice.git
cd spacelink-voice
bash install_macos.command
```
1. Grant Terminal **Accessibility** permission once: `System Settings -> Privacy & Security -> Accessibility -> Terminal`.
2. Connect your Spacelink card via **USB Type-C**, **LAN Wi-Fi**, or **VPS**, and hold `OK` to talk.

### Windows
```bat
git clone https://github.com/cnsunfishegg/spacelink-voice.git
cd spacelink-voice
install_windows.bat
```

### Linux
```bash
git clone https://github.com/cnsunfishegg/spacelink-voice.git
cd spacelink-voice
bash install_linux.sh
```

### Building & Flashing Firmware (ESP32-C3)
Requires [ESP-IDF 5.5](https://docs.espressif.com/projects/esp-idf/) and the Spacelink BSP from [Killow1998/Spacelink](https://github.com/Killow1998/Spacelink) cloned alongside this repo (or set `SPACELINK_SDK_DIR=/path/to/Spacelink`):
```bash
# First-time dual-slot OTA flash over USB (preserves nvs@0x9000 and cardid@0x356000!)
./flash_firmware.sh --init-ota /dev/ttyACM0

# Subsequent wireless OTA upgrades (over LAN Wi-Fi or VPS)
./ota_upgrade.sh wifi
```

### Optional: Bring Your Own VPS — Multi-User & Multi-Device Router (`vps/spacelink_router.py`)
No VPS address or credentials are bundled in this repository — **everyone connects their own VPS and their own devices** (and if multiple people share one VPS, each person is strictly isolated to only their own computer(s), with zero firmware changes required on v6.4 cards):

#### Option A: One-Command Interactive Wizard (Linux / macOS)
Run the wizard and enter **your own** VPS IP/domain, SSH port, username, and your devices (`NAME:PORT`, e.g. `MAC:18801,LNX:18802`):
```bash
./setup_vps_and_iphone.sh
```
It automatically deploys `spacelink_router.py` + `manage_users.py` + `systemd` service to your VPS, generates your unique 32-char personal `auth_token` (saved locally at `~/.config/spacelink-voice/auth_token`, never inside the repo), pairs your USB card if connected, and prints the exact SSH reverse tunnel command for each of your computers.

#### Option B: Manual Setup (Any OS, including Windows)
1. Copy `vps/spacelink_router.py` and `vps/manage_users.py` to `/opt/spacelink-router/` on **your own VPS**, open TCP port `18765`, and create isolated user account(s) (each user gets their own unique 32-char token and exclusive tunnel ports):
   ```bash
   python3 /opt/spacelink-router/manage_users.py add alice --backend MAC:18801 --backend LNX:18802
   python3 /opt/spacelink-router/manage_users.py add bob   --backend LNX:18803 --backend WIN:18804:opt
   python3 /opt/spacelink-router/manage_users.py list
   ```
   See `vps/users.example.json` for the JSON schema. Start the router with `python3 /opt/spacelink-router/spacelink_router.py` (send `SIGHUP` to hot-reload `users.json` without restarting; if `users.json` is absent, legacy single-user `auth_token` mode still works).
2. On **each of your own computers**, save **your own** personal token to `~/.config/spacelink-voice/auth_token` (`chmod 600`) — or run `python host/provision_remote.py --prompt-token --host-only` — and maintain loopback SSH reverse tunnel(s) to your assigned port(s):
   - Your Mac (`MAC`): `ssh -N -R 127.0.0.1:18801:127.0.0.1:18765 root@<YOUR_VPS>`
   - Your Linux (`LNX`): `ssh -N -R 127.0.0.1:18802:127.0.0.1:18765 root@<YOUR_VPS>`
   - Your Windows (`WIN`): `ssh -N -R 127.0.0.1:18804:127.0.0.1:18765 root@<YOUR_VPS>`
3. Pair **your own** card once over USB on any of your computers (pass `--vps` or `--prompt-vps` to enter your own VPS address):
   ```bash
   python host/provision_remote.py --prompt-vps
   ```
   *(For multi-user safety, `voice_daemon.py` does **not** automatically overwrite a plugged-in card's `auth_token` over USB unless `--sync-auth-usb` is explicitly passed.)*

---

## Card Controls (Right Edge Buttons, Top to Bottom)

| Button | Home (`VOICE`) | Review (`CHECK`) | Reply (`AI`) | Wi-Fi Setup |
|---|---|---|---|---|
| **`UP` (Top)** | Tap: Mute / Read-Aloud (or exit `THINK`)<br>Hold: Cycle mode (`REVIEW` → `DIRECT` → `INSTANT` → `AI BG`)<br>Double-tap: Reopen last reply<br>During REC: Cancel | Tap: Cancel draft | Tap: Prev page (or Mute on page 1)<br>Hold: Back to Home | Exit portal |
| **`DOWN` (Middle)** | Click: Hands-free talk<br>**Double-click**: Open `Spacelink-Setup` phone portal<br>**Hold**: Switch PC (`MAC` ↔ `LNX` ↔ `WIN`) on VPS, or Mic Gain locally | Tap: Next page / Re-record | Tap: Next page<br>**Hold**: Mute / Read-Aloud anytime | Exit portal |
| **`OK` (Bottom)** | Hold to talk (release to transcribe) | Tap: Confirm & send<br>Hold: Discard & re-record | Hold: Interrupt TTS & reply by voice | Exit portal |

---

## Acknowledgments
- Hardware BSP and ESP32-C3 bring-up reference: [Killow1998/Spacelink](https://github.com/Killow1998/Spacelink)
- Offline speech recognition: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) / [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)
