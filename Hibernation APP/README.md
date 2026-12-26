# Aether Sleep — Smart Windows Power Automation

[![Release](https://img.shields.io/github/v/release/Zealotch/Aether-Sleep?style=flat-square&color=00dbe9)](https://github.com/Zealotch/Aether-Sleep/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square)](LICENSE)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square)](https://github.com/Zealotch/Aether-Sleep)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square)](https://www.python.org/)

Source directory for **Aether Sleep v2.0** — a lightweight Windows smart power automation utility built with **Python**, **Eel**, and **Win32 APIs**. See the [root README](../README.md) for the full overview and user guide.

---

## Quick Start (From Source)

```powershell
git clone https://github.com/Zealotch/Aether-Sleep.git
cd "Aether-Sleep\Hibernation APP"
pip install -r requirements.txt
py main.py
```

---

## Testing & Building

```powershell
# Run automated verification suite (46/46 passing)
py test_timer_verification.py

# Syntax-check all frontend JS files
Get-ChildItem -Path UI\extracted -Filter *.js -Recurse | ForEach-Object { node --check $_.FullName }

# Build standalone Windows bundle
py -3.11 -m PyInstaller --clean --noconfirm AetherSleep.spec
```

---

## Module Layout

- **`main.py`:** Bootstrap, single-instance lock, background timer loop (SSoT), and shutdown teardown.
- **`core/`:** `state_machine.py`, `telemetry.py`, `power.py`, `window.py`, `ipc.py`, `config.py`, `i18n.py`, `monitors.py`, `storage.py`, `tray.py`.
- **`UI/extracted/`:** `index.html`, `aether-ui.css`, `style.css`, `script.js`, and modular `js/` (`api.js`, `i18n.js`, `audio.js`, `particles.js`, `clock-picker.js`, `modals.js`, `profiles.js`).

## License

MIT License — see [LICENSE](LICENSE).
