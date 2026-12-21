@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo   Spacelink Voice v6.0 - Windows Launcher (Codex/Antigravity)
echo ============================================================

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.10+ not found. Please install Python from https://www.python.org/downloads/
    echo         and check "Add python.exe to PATH".
    pause
    exit /b 1
)

if not exist "host\.venv\Scripts\python.exe" (
    echo [1/2] Creating Python virtual environment and installing dependencies...
    python -m venv "host\.venv"
    "host\.venv\Scripts\python.exe" -m pip install --upgrade pip
    "host\.venv\Scripts\python.exe" -m pip install -r "host\requirements.txt"
)

echo [2/2] Starting Spacelink Voice Daemon (auto-detects USB & Wi-Fi, Codex & Antigravity)...
echo       First run will download faster-whisper-small (~486 MB) automatically.
echo       Keep this window open; press Ctrl+C to stop.
echo.
"host\.venv\Scripts\python.exe" "host\voice_daemon.py"
pause
