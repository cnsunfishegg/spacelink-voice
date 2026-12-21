# Spacelink Voice v6.0 — Architecture & Codex Review Handoff

This document summarizes the complete design, hardware constraints, implemented features, file map, and review checklist for `spacelink-voice` so Codex (or any engineer) can quickly audit, test, or extend the codebase.

---

## 1. Hardware & Non-Negotiable Safety Constraints

- **Target Hardware**: FoloToy AI Passport / Spacelink (`ESP32-C3`, single-core RISC-V 160 MHz, 8 MB Flash, **no PSRAM**, ST7789 240×320 LCD, ES8311 audio codec mic+speaker, CW2017 battery gauge, passive standalone NTAG213 NFC not wired to MCU, no vibration motor).
- **Physical Buttons**:
  - Left edge top (above Type-C): hardware power switch only (not wired to ESP32 GPIO).
  - Right edge (3 buttons on shared `GPIO0 / ADC1_CH0` resistor ladder):
    - `UP` (top): 0 Ω -> 0 mV (because it shorts to GND, `UP+DOWN` simultaneous press is electrically indistinguishable from `UP` alone).
    - `DOWN` (middle): 1 kΩ -> ~300 mV.
    - `OK` (bottom): 2.2 kΩ -> ~595 mV.
- **Protected Flash Partitions (NEVER overwrite or move)**:
  - `nvs` at `0x9000` (24 KB, `0x6000`)
  - `cardid` at `0x356000` (16 KB, `0x4000`)
- **Dual-Slot OTA Partition Table (`firmware/partitions.csv`)**:
  - `factory` (`0x10000`, 3 MB), `otadata` (`0x310000`, 8 KB), `cardid` (`0x356000`, 16 KB untouched), `ota_0` (`0x360000`, 2.3125 MB), `ota_1` (`0x5b0000`, 2.3125 MB).
  - Bootloader rollback enabled (`CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`): newly booted OTA image confirms valid after 6s uptime via `esp_ota_mark_app_valid_cancel_rollback()`.

---

## 2. Implemented Features (v6.0)

1. **Dual-Mode Transport (USB + Wi-Fi LAN + Remote VPS Failover)**:
   - Binary framing: `SLV1` magic + 1B type + 2B LE length + payload + 2B CRC16-CCITT.
   - Control/downlink lines: UTF-8 newline-delimited `SLV:*` commands.
   - TCP authentication: 32-char token sent via `PKT_AUTH (0x0A)` verified with `hmac.compare_digest`.
2. **4-Slot Smart Multi-Wi-Fi + Plug-to-Share + Built-in Phone Captive Portal**:
   - Slots `0..2`: PSK/Open Wi-Fi (Home + Hotspot + Auto-synced); Slot `3`: WPA2-Enterprise 802.1X (`EAP-TTLS + MSCHAPv2` / `PEAP` / `TTLS-PAP`, e.g. `eduroam`).
   - Smart 2.4 GHz active scan picks strongest available configured SSID.
   - USB Plug-to-Share: host daemon reads active Wi-Fi in memory (Linux `nmcli` / Windows `netsh`) and pushes `SLV:AUTOWIFI:` or `SLV:EAP:` without logging passwords.
   - Phone Captive Portal (`firmware/main/wifi_portal.c`): double-click `DOWN` opens `Spacelink-Setup` SoftAP (`192.168.4.1`) with UDP DNS hijack (port 53), `esp_http_server` mobile web UI, live `/scan` 2.4 GHz AP list, and `/save` for both PSK and 802.1X.
3. **Bilingual High-Precision Voice Input (`host/asr_engine.py`)**:
   - Audio frontend: DC removal, 80 Hz high-pass filter, smart AGC normalization, 160 ms silence padding.
   - Default backend: `faster-whisper-small` (CTranslate2 `int8`, Silero VAD, bilingual zh+en technical `initial_prompt`, hallucination filter). Supports `whisper-turbo` (`large-v3-turbo`) and `sensevoice` fallback.
4. **On-Card Draft Review + Chinese/English Reply Viewer**:
   - Host (`host/reply_renderer.py`) renders Markdown into 224×248 2-bit anti-aliased bitmaps (Noto CJK / PingFang / Microsoft YaHei), RLE+Base64 compressed (`SLV:P0`/`PC`/`PE`).
   - Card (`firmware/main/voice_main.c`) uses a custom LVGL 9.6 streaming line decoder (13.9 KB canvas, 448 B RGB565 line buffer, zero large RAM allocation).
5. **Anti-Stutter Neural TTS Playback (`host/tts_streamer.py` + 32 KB Ring)**:
   - Background prefetch thread synthesizes upcoming sentences via `edge-tts` (`zh-CN-XiaoxiaoNeural`) -> 16 kHz PCM -> ITU-T G.711 μ-law.
   - Overflow-safe monotonic pacing + adaptive framing (`FLAG_BIG_TTS_BUF = 0x08`: 540 B chunks + 650 ms lead for v6.0's 32 KB / 2.05s ring buffer with 320 ms pre-buffer priming).
6. **Live AI Working Status (`host/agent_watcher.py`)**:
   - Watches **Antigravity**, **OpenAI Codex** (`~/.codex/sessions/**/*.jsonl`), and **Claude Code** (`~/.claude/projects/*/*.jsonl`) simultaneously.
   - Pushes `SLV:AI:THINK:<detail>`, `SLV:AI:WORK:<detail>`, and `SLV:AI:IDLE` so the card animates live thinking/tool status with an elapsed timer until the final reply arrives.
7. **Wireless Dual-Slot A/B OTA (`SLV:O0`/`OC`/`OS`/`OE`/`OA` + `host/ota_push.py`)**:
   - Streams Base64 firmware chunks over the existing authenticated Wi-Fi/VPS/USB link with 48 KB ACK windows (`PKT_OTA_ACK = 0x0C`), on-device SHA-256 verification, `esp_ota_end` + `esp_ota_set_boot_partition`, and automatic reboot + rollback guard.
8. **Cross-Platform Host Support (`host/platform_io.py`)**:
   - Linux (`xclip` + `xdotool` + `notify-send` + `nmcli`), macOS (`pbcopy` + `osascript` `Cmd+V` + `/dev/cu.usbmodem*`), Windows (Win32 `ctypes` clipboard + `keybd_event` `Ctrl+V` + `netsh` + `pyserial` VID `0x303A`).

---

## 3. Repository File Map

| Path | Responsibility |
|---|---|
| `firmware/main/voice_main.c` | Main ESP32-C3 v6.0 firmware: LVGL UI, buttons, audio I2S, 32 KB TTS ring, 4-slot Wi-Fi + 802.1X, TCP/VPS client, OTA receiver, live AI status display |
| `firmware/main/wifi_portal.c`, `.h` | SoftAP (`Spacelink-Setup`), UDP DNS captive portal, HTTP server (`/`, `/scan`, `/save`) |
| `firmware/partitions.csv`, `sdkconfig.defaults` | Dual-slot OTA layout preserving `nvs@0x9000` & `cardid@0x356000`, 20 KB LVGL pool, mbedTLS dynamic buffers, bootloader rollback |
| `host/voice_daemon.py` | Main host daemon: concurrent USB + Wi-Fi TCP/UDP + localhost OTA control (`:18767`) + multi-agent watcher |
| `host/asr_engine.py` | Audio preprocessing + `faster-whisper` / `SenseVoice` ASR engine |
| `host/agent_watcher.py` | Live session parser for Antigravity, OpenAI Codex (`rollout-*.jsonl`), and Claude Code |
| `host/platform_io.py` | Cross-platform clipboard paste, notifications, USB serial discovery, LAN IP, Wi-Fi reader |
| `host/reply_renderer.py` | Markdown cleaner + cross-platform CJK bitmap renderer + RLE/Base64 encoder |
| `host/tts_streamer.py` | Prefetched `edge-tts` -> G.711 μ-law adaptive streamer |
| `host/ota_push.py`, `ota_upgrade.sh` | Wireless OTA trigger CLI & one-command build+OTA script |
| `install_macos.command`, `install_windows.bat`, `install_linux.sh` | One-click OS launchers |
| `flash_firmware.sh`, `restore_factory.sh` | Safe USB flashing (`--init-ota`) and factory backup restore |

---

## 4. Suggested Codex Review Checklist

1. **macOS & Codex integration**: Verify `host/platform_io.py` (`_paste_macos`, `find_device_port`), `host/agent_watcher.py` (`_parse_codex` against the actual `~/.codex/sessions/**/rollout-*.jsonl` schema on this Mac), and `host/reply_renderer.py` (`PingFang.ttc`).
2. **Concurrency & protocol edge cases**: Review `SLVSession`, `PageStore`, `TTSStreamer` cancel/prefetch race conditions, and `voice_main.c` task/semaphore locking (audio vs TCP vs USB vs OTA).
3. **Memory & embedded stability (ESP32-C3, no PSRAM)**: Check stack sizes, static buffers, mbedTLS EAP + 32 KB TTS ring DRAM headroom, and OTA error/disconnect cleanup.
4. **Security**: Confirm zero secrets logged/persisted in repo, USB-only gating of `SLV:WIFI`/`SLV:EAP`/`SLV:AUTH`/`SLV:VPS`/`SLV:PORTAL`, and TCP auth enforcement when `auth_token` is present.
