# Aether Sleep — Smart Windows Power Automation

[![Release](https://img.shields.io/github/v/release/Zealotch/Aether-Sleep?style=flat-square&color=00dbe9)](https://github.com/Zealotch/Aether-Sleep/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/Zealotch/Aether-Sleep/ci-release.yml?style=flat-square&label=CI%20%26%20Build)](https://github.com/Zealotch/Aether-Sleep/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square)](LICENSE)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square)](https://github.com/Zealotch/Aether-Sleep)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square)](https://www.python.org/)

A lightweight, reliable Windows smart power automation utility & workload monitor built with **Python**, **Eel**, and **Win32 APIs**. Schedule **Hibernate**, **Sleep**, **Shutdown**, **Lock Screen**, or **Turn Off Display** using absolute wall-clock timing or real-time system sensors.

---

## Key Features

- **Absolute-Time Timer & Target Clock:** Countdown uses `datetime.now()` target timestamps (immune to loop drift) and supports both *Duration (Min)* and *Target Time (HH:MM)*.
- **Thread-Safe Keep-Awake:** `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` is managed exclusively by the background timer thread so Windows never enters idle sleep before your timer finishes.
- **6 Smart Trigger Modes:**
  - **Network (`< KB/s`):** Trigger after downloads/uploads drop below threshold.
  - **CPU Load (`< %`):** Trigger after rendering/compilation finishes.
  - **GPU Load (`< %`):** Windows PDH counter synced with Task Manager (+ `nvidia-smi`/CIM fallback).
  - **Battery Level (`< %`):** Trigger on battery discharge below threshold.
  - **Process Watcher:** Trigger when target app(s) exit (e.g., `ffmpeg.exe, blender.exe`).
  - **Multi-Condition (AND):** Require all checked sensors (CPU + GPU + Network) to be idle simultaneously.
- **Pre-Action Grace Period (`15s / 30s / 60s`):** Optional confirmation modal with **Snooze +15m**, **Cancel**, or **Run Now**.
- **COM-Safe Audio Fade-Out (`1m / 3m / 5m`):** Smoothly ramps master volume down before execution and restores it on cancel or wake.
- **Auto-Wake Alarm:** Uses Windows `CreateWaitableTimerW` to wake the PC from Sleep/Hibernate at a chosen time.
- **Saved Routines & JSON Backup:** Save one-click presets/routines and export/import settings as JSON.
- **10 Languages + RTL Support:** English (default), 中文 (简体), हिन्दी, Español, Français, العربية (RTL), বাংলা, Português, Русский, Bahasa Indonesia.
- **Insights & Power Diagnostics:** Execution history, estimated kWh saved, Windows Hibernate/S3/Modern Standby checks, and one-click **Copy Full Report**.

---

## Installation

### Option 1: Windows Installer / Portable ZIP (Recommended)
Download the latest release from [GitHub Releases](https://github.com/Zealotch/Aether-Sleep/releases):
- `AetherSleep-Setup-2.0.0.exe` (Inno Setup installer)
- `AetherSleep-2.0.0-Windows-Portable.zip` (extract and run `AetherSleep.exe`)

### Option 2: Run from Source
```powershell
git clone https://github.com/Zealotch/Aether-Sleep.git
cd Aether-Sleep
pip install -r requirements.txt
py main.py
```

---

## Testing & Building

```powershell
# Run automated backend verification suite (31 tests)
py test_timer_verification.py

# Build standalone Windows bundle (~29 MB)
py -3.11 -m PyInstaller --clean --noconfirm AetherSleep.spec
```

---

## Architecture

- **`main.py`:** Single-instance lock, Eel API, `background_timer_loop()` (single source of truth), and gevent-safe `_state_dirty` UI push.
- **`core/`:** `config.py`, `i18n.py`, `monitors.py`, `power.py`, `storage.py`, `tray.py`, `window.py`.
- **`UI/extracted/`:** `index.html`, `aether-ui.css`, `style.css`, `script.js`, and modular `js/` (`i18n.js`, `audio.js`, `particles.js`, `clock-picker.js`, `modals.js`, `profiles.js`).

## License

MIT License — see [LICENSE](LICENSE).
