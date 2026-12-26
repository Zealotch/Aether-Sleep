<p align="center">
  <img src="assets/AetherSleep_Icon.png" alt="Aether Sleep Logo" width="128" height="128">
</p>

<h1 align="center">Aether Sleep</h1>

<p align="center">
  <strong>Smart Power Automation for Windows</strong>
</p>

<p align="center">
  <a href="https://github.com/Zealotch/Aether-Sleep/releases"><img src="https://img.shields.io/github/v/release/Zealotch/Aether-Sleep?style=flat-square&color=00dbe9" alt="Latest Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square" alt="Windows 10/11">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square" alt="Python 3.11+">
</p>

<p align="center">
  <a href="#key-features">Key Features</a> •
  <a href="#how-to-use">How to Use</a> •
  <a href="#installation">Installation</a> •
  <a href="#architecture--tech-stack">Architecture</a> •
  <a href="#verification--testing">Testing</a>
</p>

---

## Overview

**Aether Sleep** is a lightweight Windows desktop utility that automates **Hibernate**, **Sleep**, and **Shutdown** using absolute wall-clock **Timers** or real-time **Smart Activity Triggers**.

It is built for unattended workloads—such as overnight game downloads, video renders, builds, or background jobs—so your PC completes its work without Windows prematurely idle-sleeping, then powers down cleanly instead of running all night.

<p align="center">
  <img src="assets/AetherSleep_Preview.png" alt="Aether Sleep v2.0 UI Preview" width="820">
</p>

---

## Key Features

### Split Mode Selector (Zero-Scroll UI)
- Separate **Trigger** (`Timer` | `Smart Trigger`) and **Power Action** (`Hibernate` | `Sleep` | `Shutdown`) selectors—all options visible at once with no scrolling dropdowns.
- Dynamic 1-line mode summary that updates live for the selected combination, paired with an at-a-glance comparison popover.
- Automatic Windows capability detection (`IsPwrHibernateAllowed`) that flags Hibernate as unavailable if disabled in OS settings.

### Smart Activity Triggers
- **Network:** Per-adapter selection with `All Physical (Auto)` default (automatically excludes VPN, tunnel, loopback, and virtual adapters such as Wintun, WireGuard, Tailscale, and ZeroTier to prevent double-counting), smoothed with a **10-second rolling average** and sustained-duration verification.
- **CPU & GPU:** Thread-safe single-producer telemetry (`psutil` + Windows PDH GPU engine counters with fallback) and warmup-tick protection to prevent false `0%` triggers on startup.
- **Process Watcher:** Exact executable name matching (e.g., `ffmpeg.exe`, `blender.exe`) instead of fragile substring matching.
- **Battery & Multi-Condition (AND):** Trigger on low battery threshold or require multiple sensors (CPU, GPU, Network) to be idle simultaneously.

### Fail-Safe Reliability
- **Cancelable Grace Countdown & Origin-Aware Snooze (+15m):** Displays an unmistakable auto-execution countdown (`Runs automatically at 0s — no confirmation needed`) with one-click **Snooze +15m**, **Cancel**, and **Run Now**. Snoozing from **Smart Trigger** returns to `MONITORING` with a 15-minute cooldown instead of converting into a blind timer.
- **Wake-After-Stale-Expiry & Clock-Jump Guards:** Aborts stale persisted timers (`diff < -60s`) on wake/restart and resets consecutive idle buffers whenever a suspend/freeze jump (`tick_gap > 10s`) occurs.
- **Thread-Owned Keep-Awake:** `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` is owned strictly by the background timer thread and guaranteed to release before OS power execution or exit.
- **Runtime Dry-Run Mode:** Exercise the complete scheduling, sensor, and grace-countdown lifecycle safely without hibernating or shutting down your PC, backed by an always-visible warning banner.
- **Auto-Exit After Sleep / Hibernate (`exitAfterAction`):** Optionally closes the UI window, backend process, and tray cleanly around Sleep/Hibernate so your desktop wakes up clean—with built-in safety guards for **Auto-Wake**, **Dry-Run**, and **action failure** recovery.
- **Audio Fade-Out & Auto-Wake:** Gradual master volume ramp-down (`pycaw`) before execution and hardware wake scheduling (`CreateWaitableTimerW`).

### Daily-Driver Polish
- **Interactive Status Pills:** Click `Grace` or `Dry-Run` pills beneath the timer ring to jump straight to their Settings row, or click `Auto-Exit` to toggle it live.
- **Themes, Tray & Shortcuts:** Multiple built-in themes, System Tray integration, and keyboard shortcuts (`Ctrl+,` for Settings, `Space` to Start/Cancel, `Esc` to close modals/popovers).
- **Diagnostics & Localization:** Atomic JSON persistence, rotating logs at `%APPDATA%\AetherSleep\app.log`, execution history/insights, and **English / Indonesian** UI localization (with safe English fallback across additional languages).

---

## How to Use

1. **Choose a Trigger:** Select **Timer** (Duration in minutes or Target Time `HH:MM`) or **Smart Trigger** (activity-based monitoring).
2. **Choose a Power Action:** Pick **Hibernate**, **Sleep**, or **Shutdown**.
3. **Configure Parameters:** Pick a quick preset, enter a custom time, or configure your Smart Trigger sensor threshold and sustained idle duration.
4. **Click Start:** Aether Sleep keeps Windows awake while active, enters the cancelable Grace Countdown when finished, and executes the selected power action.

### Example: Unattended Large Game Download
1. Select **Smart Trigger** → **Hibernate** (or **Shutdown**).
2. Set Sensor Type to **Network (`< KB/s`)** and keep Network Adapter on **All Physical (Auto)** (or pick your specific Wi-Fi/Ethernet NIC).
3. Set Threshold to `500 KB/s` and Sustained Duration to `5` minutes.
4. *(Optional)* Enable **Dry-Run Mode** in Settings (`Ctrl+,`) on your first test, or enable **Exit Aether Sleep after Sleep / Hibernate** for a clean desktop on wake.
5. Click **Start Hibernate**—once your download finishes and the 10-second rolling average stays below `500 KB/s` for 5 consecutive minutes, the Grace Countdown runs and hibernates the PC automatically.

---

## Installation

### Option A — Portable Release (`v2.0.0`, Recommended)
1. Open the **[GitHub Releases](https://github.com/Zealotch/Aether-Sleep/releases)** page.
2. Download `AetherSleep-v2.0.0-win64.zip` from the **v2.0.0** release.
3. Extract the archive and run `AetherSleep.exe`.

### Option B — Run from Source
Requires **Windows 10 / 11 (64-bit)** and **Python 3.11+**:

```powershell
git clone https://github.com/Zealotch/Aether-Sleep.git
cd "Aether-Sleep\Hibernation APP"
pip install -r requirements.txt
py main.py
```

---

## Architecture & Tech Stack

Aether Sleep enforces a strict backend Single Source of Truth (SSoT) with modular separation of concerns inside `Hibernation APP/`:

| Module | Responsibility |
| :--- | :--- |
| `main.py` | Application bootstrap, single-instance lock, background timer loop, and explicit teardown sequence |
| `core/state_machine.py` | Explicit deterministic `SchedulerState` (`IDLE`, `ARMED`, `MONITORING`, `GRACE_COUNTDOWN`, `EXECUTING`), stale-expiry guard, and origin-aware snooze |
| `core/telemetry.py` | Single-producer `TelemetryCollector` with warmup skip, 10s rolling network average, NIC filtering, PDH GPU counters, and lazy idle pause |
| `core/power.py` | `SetThreadExecutionState` lifecycle, `shutdown /h` (`CREATE_NO_WINDOW`), `SetSuspendState` + `SeShutdownPrivilege`, Auto-Wake, and autostart registry |
| `core/window.py` | Strict `is_app_window()` Win32 HWND matcher (`Chrome_WidgetWin_1` + exact title/suffix) that never targets normal browser tabs |
| `core/ipc.py` | Lean 16-endpoint `@eel.expose` IPC contract |
| `UI/extracted/js/api.js` | Single frontend IPC gateway (`window.AetherAPI`) with WebSocket disconnect detection and safe state resync (zero direct `eel.` calls outside `api.js`) |

**Tech Stack:** Python 3.11+, Eel, `psutil`, Windows PDH & Win32 APIs (`ctypes`), `pycaw`, `pystray`, `winotify`, and Vanilla HTML/CSS/JavaScript.

---

## Verification & Testing

Run the automated backend & state-machine verification suite (46 tests) and frontend syntax checks from `Hibernation APP/`:

```powershell
cd "Hibernation APP"

# Backend & state machine verification suite (46/46 passing)
py test_timer_verification.py

# Frontend JS syntax check (all modules)
Get-ChildItem -Path UI\extracted -Filter *.js -Recurse | ForEach-Object { node --check $_.FullName }
```

---

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
