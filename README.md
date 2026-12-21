# Spacelink Voice v6.0

Wireless bidirectional AI voice controller & reader for **FoloToy AI Passport / Spacelink (ESP32-C3)**.

- **Full Feature Summary (中文完整功能总结)**: see [FEATURES.md](FEATURES.md)
- **Architecture & Code Review Handoff**: see [CODEX_HANDOFF.md](CODEX_HANDOFF.md)

## Highlights

- **Cross-Platform Host (Windows / macOS / Linux)**: Bilingual Mandarin + English offline ASR (`faster-whisper-small` int8), prefetched anti-stutter neural TTS (`edge-tts` -> G.711 μ-law), CJK bitmap LCD rendering (Noto CJK / PingFang / Microsoft YaHei).
- **Multi-Agent Live Sync**: Automatically watches **OpenAI Codex** (`~/.codex/sessions`), **Google Antigravity**, and **Claude Code** — animates live `THINK / WORK` status with elapsed timer on the card, renders replies, and streams speech back.
- **v6.0 ESP32-C3 Firmware**:
  - **Wireless Dual-Slot A/B OTA** over LAN Wi-Fi or remote VPS tunnel (SHA-256 verified + automatic bootloader rollback, keeping factory `nvs@0x9000` and `cardid@0x356000` untouched).
  - **Built-in Phone Captive Portal (`Spacelink-Setup`)**: double-click `DOWN` to configure Home Wi-Fi, Hotspot, or Campus 802.1X (`eduroam`) directly from iPhone/Android.
  - **USB Plug-to-Share Wi-Fi** + **4-Slot Smart Multi-Wi-Fi** + **32 KB (2.05s) jitter-proof TTS buffer**.

## Quick Start

### macOS (for Codex / Antigravity)
```bash
git clone https://github.com/cnsunfishegg/spacelink-voice.git
cd spacelink-voice
bash install_macos.command
```
1. Grant Terminal **Accessibility** permission once: `System Settings -> Privacy & Security -> Accessibility -> Terminal`.
2. Connect your Spacelink card via **USB Type-C** or **same-LAN Wi-Fi**, open **Codex**, and hold `OK` on the card to talk.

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

## Card Controls (Right Edge Buttons)
- **`OK` (Bottom)**: Hold to talk (release to transcribe); tap to confirm in Review view.
- **`DOWN` (Middle)**: Click for hands-free talk; **Double-click** to open `Spacelink-Setup` phone Wi-Fi portal; Hold to cycle Mic Gain.
- **`UP` (Top)**: Tap to toggle **Mute / Read Aloud**; Hold to cycle Send Mode (`REVIEW` / `DIRECT` / `INSTANT`); Double-click to reopen last AI reply.
