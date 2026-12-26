"""Local activity history and lifetime statistics storage for Aether Sleep."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).parent
else:
    BASE_DIR = Path(__file__).resolve().parent


def _resolve_data_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "AetherSleep"
    return Path.home() / ".aethersleep"


LEGACY_HISTORY_FILE = BASE_DIR / "data" / "history.json"
DATA_DIRECTORY = _resolve_data_dir()
HISTORY_FILE = DATA_DIRECTORY / "history.json"
STATS_FILE = DATA_DIRECTORY / "stats.json"
MAX_ENTRIES = 100

_lock = threading.Lock()
_migrated = False


def _atomic_write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
            json.dump(payload, tmp_file, ensure_ascii=False)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _classify_entry(entry: dict[str, str]) -> str | None:
    ev_type = entry.get("event_type")
    if ev_type == "execute":
        return "hibernations"
    if ev_type == "schedule":
        return "schedules"
    if ev_type == "cancel":
        return "cancels"
    if not ev_type:
        msg = entry.get("message", "")
        if "Menjalankan aksi: HIBERNATE" in msg or "Mengeksekusi aksi: HIBERNATE" in msg:
            return "hibernations"
        if "Menjadwalkan" in msg or "Tidur disetel" in msg:
            return "schedules"
        if "Jadwal dibatalkan" in msg or "Membatalkan" in msg:
            return "cancels"
    return None


def _read_history_unlocked() -> list[dict[str, str]]:
    global _migrated
    if not _migrated:
        _migrated = True
        if not HISTORY_FILE.exists() and LEGACY_HISTORY_FILE.exists():
            try:
                legacy_raw = json.loads(LEGACY_HISTORY_FILE.read_text(encoding="utf-8"))
                if isinstance(legacy_raw, list):
                    valid = [e for e in legacy_raw if isinstance(e, dict) and "time" in e and "message" in e]
                    _atomic_write_json(HISTORY_FILE, valid[-MAX_ENTRIES:])
            except (json.JSONDecodeError, OSError):
                pass
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return []
        return [entry for entry in data if isinstance(entry, dict) and "time" in entry and "message" in entry]
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return []


def _read_or_init_stats_unlocked(entries: list[dict[str, str]] | None = None) -> dict[str, object]:
    default_actions = {"hibernate": 0, "sleep": 0, "shutdown": 0, "lock": 0, "display_off": 0}
    try:
        raw = json.loads(STATS_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw_actions = raw.get("actions") if isinstance(raw.get("actions"), dict) else {}
            actions = {k: int(raw_actions.get(k, 0)) for k in default_actions}
            return {
                "hibernations": int(raw.get("hibernations", 0)),
                "schedules": int(raw.get("schedules", 0)),
                "cancels": int(raw.get("cancels", 0)),
                "actions": actions,
            }
    except (FileNotFoundError, json.JSONDecodeError, OSError, ValueError, TypeError):
        pass

    if entries is None:
        entries = _read_history_unlocked()
    counts: dict[str, object] = {"hibernations": 0, "schedules": 0, "cancels": 0, "actions": dict(default_actions)}
    for entry in entries:
        bucket = _classify_entry(entry)
        if bucket:
            counts[bucket] = int(counts[bucket]) + 1
            if bucket == "hibernations":
                act = entry.get("action_name")
                if act in counts["actions"]:
                    counts["actions"][act] += 1
    try:
        _atomic_write_json(STATS_FILE, counts)
    except OSError:
        pass
    return counts


def add_history(message: str, event_type: str = None, action_name: str = None) -> None:
    new_entry: dict[str, str] = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "message": message,
    }
    if event_type:
        new_entry["event_type"] = event_type
    if action_name:
        new_entry["action_name"] = action_name

    with _lock:
        entries = _read_history_unlocked()
        counts = _read_or_init_stats_unlocked(entries)
        entries.append(new_entry)
        _atomic_write_json(HISTORY_FILE, entries[-MAX_ENTRIES:])

        bucket = _classify_entry(new_entry)
        if bucket:
            counts[bucket] = int(counts[bucket]) + 1
            if bucket == "hibernations" and action_name in counts["actions"]:
                counts["actions"][action_name] += 1
            _atomic_write_json(STATS_FILE, counts)


def clear_history(reset_stats: bool = False) -> bool:
    with _lock:
        try:
            _atomic_write_json(HISTORY_FILE, [])
            if reset_stats:
                _atomic_write_json(
                    STATS_FILE,
                    {
                        "hibernations": 0,
                        "schedules": 0,
                        "cancels": 0,
                        "actions": {"hibernate": 0, "sleep": 0, "shutdown": 0, "lock": 0, "display_off": 0},
                    },
                )
            return True
        except OSError:
            return False


def get_history() -> list[dict[str, str]]:
    with _lock:
        return _read_history_unlocked()


def get_stats() -> dict[str, object]:
    with _lock:
        counts = _read_or_init_stats_unlocked()

    hibs = int(counts["hibernations"])
    hours_saved = hibs * 6
    kwh_saved = round(hours_saved * 0.05, 2)

    return {
        "hibernations": hibs,
        "schedules": int(counts["schedules"]),
        "cancels": int(counts["cancels"]),
        "hours_saved": hours_saved,
        "kwh_saved": kwh_saved,
        "actions": dict(counts["actions"]),
    }
