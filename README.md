# Spacelink Voice v6.0

Wireless bidirectional AI voice controller & reader for **FoloToy AI Passport / Spacelink (ESP32-C3)**.

- **Cross-Platform Host**: Windows, macOS, and Linux (`faster-whisper-small` int8 bilingual Mandarin + English ASR, smooth prefetched neural TTS, CJK LCD rendering).
- **Multi-Agent Live Sync**: Watches **OpenAI Codex** (`~/.codex/sessions`), **Google Antigravity**, and **Claude Code** — shows live `THINK / WORK` status on the card, renders Chinese/English replies, and streams audio back.
- **v6.0 ESP32-C3 Firmware**: Dual-slot A/B wireless OTA (LAN + VPS + bootloader rollback), built-in `Spacelink-Setup` iPhone Captive Portal Wi-Fi configurator, 4-slot smart Wi-Fi (Home + Hotspot + WPA2-Enterprise 802.1X `eduroam`), 32 KB (2s) jitter-proof TTS buffer.

## Quick Start on macOS (for Codex / Antigravity)

```bash
git clone https://github.com/cnsunfishegg/spacelink-voice.git
cd spacelink-voice
bash install_macos.command
```

1. Grant Terminal **Accessibility** permission once: `System Settings -> Privacy & Security -> Accessibility -> Terminal`.
2. Connect your Spacelink card over **Wi-Fi (same LAN)** or **USB Type-C**, open **Codex**, and press `OK` on the card to talk!

## Quick Start on Windows

```bat
git clone https://github.com/cnsunfishegg/spacelink-voice.git
cd spacelink-voice
install_windows.bat
```

## Quick Start on Linux

```bash
git clone https://github.com/cnsunfishegg/spacelink-voice.git
cd spacelink-voice
bash install_linux.sh
```

## Card Controls (Right Edge Buttons)
- **`OK` (Bottom)**: Hold to talk (release to transcribe); tap to confirm in Review view.
- **`DOWN` (Middle)**: Click for hands-free talk; **Double-click** to open `Spacelink-Setup` phone Wi-Fi portal; Hold to cycle Mic Gain.
- **`UP` (Top)**: Tap to toggle **Mute / Read Aloud**; Hold to cycle Send Mode (`REVIEW` / `DIRECT` / `INSTANT`); Double-click to reopen last AI reply.
