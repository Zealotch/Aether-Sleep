# Changelog

All notable changes to **Aether Sleep** are documented in this file.

## [2.0.0] - 2026-12-19

### Added
- **Design System v2.0 (`UI/extracted/aether-ui.css`):** Extracted and unified UI tokens, custom themed checkboxes, thin internal scrollbars, and full LTR/RTL (`dir="rtl"`) drawer symmetry.
- **Redesigned Settings & Extras Drawer:** 4 grouped cards (*General*, *Power & Safety*, *Window & Visual*, *Data & Shortcuts*) with icon badges, sticky glass header, and sticky footer with version badge, manual **Check for Updates** (GitHub Releases API), and **GitHub** link.
- **Armed Modifiers Pill Strip:** Live modifier pills below the circular timer dial (*Grace*, *Fade*, *Wake*, *Topmost*) that open Settings on click.
- **Configurable Grace Period (`15s / 30s / 60s`) & Audio Fade-Out (`1m / 3m / 5m`):** Persisted in `settings.json` and honored by both UI and System Tray quick-start.
- **Reset Settings to Defaults (`reset_settings()`):** Two-click inline confirmation that resets settings & presets while preserving lifetime execution stats.
- **Power Diagnostics Toolbar:** Added **Refresh** (bypasses 15s cache) and **Copy Full Report** buttons, plus colored action breakdown pills in Insights.
- **Open-Source Release Readiness:** Added `LICENSE` (MIT), `CHANGELOG.md`, GitHub Issue Templates, and automated Inno Setup + Portable ZIP + `SHA256SUMS.txt` GitHub Release workflow.

### Fixed
- **Arabic RTL Drawer:** Fixed `#extra-panel` slide-in/out direction when `html[dir="rtl"]` is active.
- **Consistent English Backend Labels:** Updated `ACTION_LABELS["display_off"]` and Process Watcher smart summary strings (`ACTIVE` / `DONE`).

## [1.5.0] - 2026-12-12

### Added
- Modularized backend (`core/config.py`, `core/i18n.py`, `core/monitors.py`, `core/power.py`, `core/storage.py`, `core/tray.py`, `core/window.py`).
- 10-language UI & Tray localization (`en, zh, hi, es, fr, ar, bn, pt, ru, id`) with English default.
- Task Manager-synced Windows PDH GPU monitor, Process Watcher, and Multi-Condition (AND) Smart Trigger.
- Pre-Action Grace Period, COM-safe Audio Fade-Out with post-resume retry, Auto-Wake (`CreateWaitableTimerW`), and JSON Backup/Restore.

## [1.0.0] - 2026-07-22

### Added
- Initial release with absolute-time countdown, `SetThreadExecutionState` keep-awake on background thread, System Tray, and Glassmorphism UI.
