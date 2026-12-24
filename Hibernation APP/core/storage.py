"""Thread-safe atomic JSON storage for settings, presets, and active schedules."""

import json
import os
import threading

from core.config import atomic_write_json, logger

DEFAULT_PRESETS = [15, 30, 45, 60]
DEFAULT_PROFILES = [
    {
        "id": "render_night",
        "name": "Night Render",
        "action_value": "hibernate_smart",
        "timer_sub_mode": "duration",
        "minutes": 45,
        "target_clock": "",
        "smart_type": "combined",
        "smart_threshold": 15,
        "smart_duration": 5,
        "smart_extra": {"use_cpu": True, "use_gpu": True, "use_network": True, "cpu": 15, "gpu": 15, "network": 50},
        "prevent_sleep": True,
        "fade_out": False,
        "grace_period": True,
        "wake_time": "",
    },
    {
        "id": "sleep_movie",
        "name": "Movie Sleep",
        "action_value": "sleep_timer",
        "timer_sub_mode": "duration",
        "minutes": 45,
        "target_clock": "",
        "smart_type": "network",
        "smart_threshold": 50,
        "smart_duration": 5,
        "smart_extra": {},
        "prevent_sleep": True,
        "fade_out": True,
        "grace_period": True,
        "wake_time": "",
    },
    {
        "id": "download_done",
        "name": "Download Done",
        "action_value": "hibernate_smart",
        "timer_sub_mode": "duration",
        "minutes": 30,
        "target_clock": "",
        "smart_type": "network",
        "smart_threshold": 50,
        "smart_duration": 5,
        "smart_extra": {},
        "prevent_sleep": True,
        "fade_out": False,
        "grace_period": True,
        "wake_time": "",
    },
]
_storage_lock = threading.Lock()


def get_presets_file(data_dir):
    return os.path.join(data_dir, "presets.json")


def get_profiles_file(data_dir):
    return os.path.join(data_dir, "profiles.json")


def get_schedule_file(data_dir):
    return os.path.join(data_dir, "schedule.json")


def get_settings_file(data_dir):
    return os.path.join(data_dir, "settings.json")


def _read_json_unlocked(path, expected_type, default):
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, expected_type):
                    return data
    except Exception:
        pass
    return default() if callable(default) else default


def get_presets(data_dir):
    with _storage_lock:
        return list(_read_json_unlocked(get_presets_file(data_dir), list, lambda: list(DEFAULT_PRESETS)))


def add_preset(data_dir, minutes):
    with _storage_lock:
        path = get_presets_file(data_dir)
        presets = list(_read_json_unlocked(path, list, lambda: list(DEFAULT_PRESETS)))
        if minutes not in presets:
            presets.append(minutes)
            presets.sort()
            try:
                atomic_write_json(path, presets)
            except Exception as e:
                logger.warning("Failed saving presets.json: %s", e)
        return presets


def remove_preset(data_dir, minutes):
    with _storage_lock:
        path = get_presets_file(data_dir)
        presets = list(_read_json_unlocked(path, list, lambda: list(DEFAULT_PRESETS)))
        if minutes in presets:
            presets.remove(minutes)
            try:
                atomic_write_json(path, presets)
            except Exception as e:
                logger.warning("Failed saving presets.json: %s", e)
        return presets


def get_all_settings(data_dir):
    with _storage_lock:
        return dict(_read_json_unlocked(get_settings_file(data_dir), dict, dict))


def get_setting(data_dir, key, default_val=None):
    with _storage_lock:
        data = _read_json_unlocked(get_settings_file(data_dir), dict, dict)
        return data.get(key, default_val)


def save_setting(data_dir, key, value):
    with _storage_lock:
        path = get_settings_file(data_dir)
        data = dict(_read_json_unlocked(path, dict, dict))
        data[key] = value
        try:
            atomic_write_json(path, data)
            return True
        except Exception as e:
            logger.warning("Failed saving settings.json: %s", e)
            return False


def write_schedule(data_dir, payload):
    with _storage_lock:
        atomic_write_json(get_schedule_file(data_dir), payload)


def delete_schedule(data_dir):
    with _storage_lock:
        path = get_schedule_file(data_dir)
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass


def reset_settings_and_presets(data_dir):
    with _storage_lock:
        for path in (get_settings_file(data_dir), get_presets_file(data_dir)):
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError as e:
                logger.warning("Failed resetting %s: %s", path, e)


def get_profiles(data_dir):
    with _storage_lock:
        path = get_profiles_file(data_dir)
        if not os.path.exists(path):
            return [dict(p) for p in DEFAULT_PROFILES]
        data = _read_json_unlocked(path, list, lambda: [dict(p) for p in DEFAULT_PROFILES])
        return [p for p in data if isinstance(p, dict) and p.get("id") and p.get("name")]


def save_profile(data_dir, profile):
    if not isinstance(profile, dict):
        return None
    name = str(profile.get("name") or "").strip()[:36]
    if not name:
        return None
    pid = str(profile.get("id") or "").strip()
    if not pid:
        slug = "".join(ch if ch.isalnum() else "_" for ch in name.lower()).strip("_")[:24] or "profile"
        pid = f"{slug}_{os.urandom(2).hex()}"
    clean = {
        "id": pid,
        "name": name,
        "action_value": str(profile.get("action_value") or "hibernate_timer"),
        "timer_sub_mode": "clock" if profile.get("timer_sub_mode") == "clock" else "duration",
        "minutes": max(1, min(10080, int(profile.get("minutes") or 30))),
        "target_clock": str(profile.get("target_clock") or "")[:5],
        "smart_type": str(profile.get("smart_type") or "network"),
        "smart_threshold": float(profile.get("smart_threshold") if profile.get("smart_threshold") not in (None, "") else 50),
        "smart_duration": max(1.0, float(profile.get("smart_duration") or 5)),
        "smart_extra": dict(profile.get("smart_extra")) if isinstance(profile.get("smart_extra"), dict) else {},
        "prevent_sleep": bool(profile.get("prevent_sleep", True)),
        "fade_out": bool(profile.get("fade_out", False)),
        "grace_period": bool(profile.get("grace_period", True)),
        "wake_time": str(profile.get("wake_time") or "")[:5],
    }
    with _storage_lock:
        path = get_profiles_file(data_dir)
        if os.path.exists(path):
            profiles = [p for p in _read_json_unlocked(path, list, list) if isinstance(p, dict) and p.get("id")]
        else:
            profiles = [dict(p) for p in DEFAULT_PROFILES]
        replaced = False
        for i, item in enumerate(profiles):
            if item.get("id") == pid:
                profiles[i] = clean
                replaced = True
                break
        if not replaced:
            if len(profiles) >= 12:
                profiles = profiles[-11:]
            profiles.append(clean)
        try:
            atomic_write_json(path, profiles)
        except Exception as e:
            logger.warning("Failed saving profiles.json: %s", e)
        return profiles


def delete_profile(data_dir, profile_id):
    with _storage_lock:
        path = get_profiles_file(data_dir)
        if os.path.exists(path):
            profiles = [p for p in _read_json_unlocked(path, list, list) if isinstance(p, dict) and p.get("id")]
        else:
            profiles = [dict(p) for p in DEFAULT_PROFILES]
        profiles = [p for p in profiles if p.get("id") != profile_id]
        try:
            atomic_write_json(path, profiles)
        except Exception as e:
            logger.warning("Failed deleting profile: %s", e)
        return profiles
