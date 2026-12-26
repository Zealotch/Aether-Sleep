"""Lean, decoupled IPC contract between Aether Sleep frontend and backend."""

from datetime import datetime, timedelta
import json
import os
import urllib.error
import urllib.request
import webbrowser

import activity_history
from core.config import (
    APP_VERSION,
    GITHUB_REPO,
    VALID_ACTIONS,
    VALID_MODES,
    VALID_SMART_TYPES,
    atomic_write_json,
    logger,
)
from core import power as _power
from core.state_machine import STALE_EXPIRY_THRESHOLD_SECS
from core import storage as _storage
from core.telemetry import (
    ALL_PHYSICAL_INTERFACE,
    get_running_processes as _get_running_processes,
    list_network_interfaces as _list_network_interfaces,
)
from core import window as _window


def parse_semver(tag):
    clean = str(tag or "").strip().lstrip("vV").split("-", 1)[0]
    parts = []
    for seg in clean.split(".")[:3]:
        digits = "".join(ch for ch in seg if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


class AetherIPC:
    """Single clean API surface (16 endpoints) with zero redundant or dead methods."""

    def __init__(self, app):
        self._app = app

    def _build_smart_config(self, smart_type, smart_threshold, smart_duration, smart_extra):
        tr = self._app._tr
        if smart_type not in VALID_SMART_TYPES:
            return None, tr("err_smart_type", stype=smart_type)
        try:
            dur_val = float(smart_duration)
        except (ValueError, TypeError):
            return None, tr("err_smart_dur_num")
        if dur_val <= 0 or dur_val > 1440:
            return None, tr("err_smart_dur_range")

        extra = smart_extra if isinstance(smart_extra, dict) else {}
        nic_override = str(extra.get("network_interface") or "").strip()

        if smart_type == "process":
            proc_name = str(extra.get("process_name") or "").strip()
            if not proc_name and isinstance(smart_threshold, str) and not smart_threshold.strip().isdigit():
                proc_name = smart_threshold.strip()
            if not proc_name:
                return None, tr("err_proc_required")
            return {
                "type": "process",
                "threshold": 0,
                "duration": dur_val * 60.0,
                "process_name": proc_name,
            }, None

        if smart_type == "combined":
            use_cpu = bool(extra.get("use_cpu", True))
            use_gpu = bool(extra.get("use_gpu", True))
            use_net = bool(extra.get("use_network", True))
            if not (use_cpu or use_gpu or use_net):
                return None, tr("err_comb_select")
            try:
                cpu_t = float(extra.get("cpu", 15))
                gpu_t = float(extra.get("gpu", 15))
                net_t = float(extra.get("network", 50))
            except (ValueError, TypeError):
                return None, tr("err_comb_num")
            if not (0 <= cpu_t <= 100 and 0 <= gpu_t <= 100 and net_t >= 0):
                return None, tr("err_comb_range")
            cfg = {
                "type": "combined",
                "threshold": 0,
                "duration": dur_val * 60.0,
                "combined": {
                    "use_cpu": use_cpu,
                    "use_gpu": use_gpu,
                    "use_network": use_net,
                    "cpu": cpu_t,
                    "gpu": gpu_t,
                    "network": net_t,
                },
            }
            if nic_override:
                cfg["network_interface"] = nic_override
            return cfg, None

        try:
            thresh_val = float(smart_threshold)
        except (ValueError, TypeError):
            return None, tr("err_thresh_num")
        if thresh_val < 0 or (smart_type != "network" and thresh_val > 100):
            return None, tr("err_thresh_range")
        cfg = {"type": smart_type, "threshold": thresh_val, "duration": dur_val * 60.0}
        if nic_override:
            cfg["network_interface"] = nic_override
        return cfg, None

    def restore_persisted_schedule(self):
        app = self._app
        with app.state_lock:
            if app.state.is_active:
                return {
                    "action": app.state.current_action,
                    "target_time": app.state.target_time.isoformat() if app.state.target_time else None,
                    "total_duration": app.state.total_duration,
                    "prevent_sleep": app.state.prevent_sleep_flag,
                    "mode": app.state.current_mode,
                    "dry_run": app.state.dry_run,
                    "smart_config": dict(app.state.smart_trigger_config),
                    "extra_config": dict(app.state.extra_config),
                }

        schedule_file = app.get_schedule_file()
        if not os.path.exists(schedule_file):
            return None

        try:
            with open(schedule_file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            _storage.delete_schedule(app.get_data_dir())
            return None

        if not isinstance(data, dict) or data.get("mode") != "timer":
            _storage.delete_schedule(app.get_data_dir())
            return None

        try:
            tt_str = data.get("target_time")
            action = data.get("action")
            if not tt_str or action not in VALID_ACTIONS:
                _storage.delete_schedule(app.get_data_dir())
                return None
            now = datetime.now()
            tt = datetime.fromisoformat(tt_str)
            diff = (tt - now).total_seconds()
            if diff <= 0:
                _storage.delete_schedule(app.get_data_dir())
                if diff < -STALE_EXPIRY_THRESHOLD_SECS:
                    logger.warning("Discarded stale schedule.json expired %.1fs ago", -diff)
                return None

            extra_cfg = data.get("extra_config", {}) if isinstance(data.get("extra_config"), dict) else {}
            grace_sec = max(0, min(300, int(extra_cfg.get("grace_seconds", 0) or 0)))
            is_dry_run = bool(extra_cfg.get("dry_run", False))
            with app.state_lock:
                app.state.arm_timer(
                    action=action,
                    target_time=tt,
                    total_duration=int(data.get("total_duration", 0)) or max(1, int(diff)),
                    prevent_sleep=bool(data.get("prevent_sleep", False)),
                    extra_config=extra_cfg,
                    grace_seconds=grace_sec,
                    dry_run=is_dry_run,
                    now=now,
                )
                return {
                    "action": app.state.current_action,
                    "target_time": tt_str,
                    "total_duration": app.state.total_duration,
                    "prevent_sleep": app.state.prevent_sleep_flag,
                    "mode": app.state.current_mode,
                    "dry_run": app.state.dry_run,
                    "smart_config": {},
                    "extra_config": dict(app.state.extra_config),
                }
        except Exception as e:
            logger.warning("Invalid schedule.json discarded: %s", e)
            _storage.delete_schedule(app.get_data_dir())
            return None

    # --- 16 Exposed Lean IPC Endpoints ---

    def get_bootstrap(self):
        app = self._app
        data_dir = app.get_data_dir()
        settings = _storage.get_all_settings(data_dir)
        settings.setdefault("exitAfterAction", False)
        nics = _list_network_interfaces(psutil_mod=app.psutil)
        valid_nic_ids = {n["id"] for n in nics}
        saved_nic = str(settings.get("networkInterface") or ALL_PHYSICAL_INTERFACE).strip()
        if saved_nic not in valid_nic_ids:
            saved_nic = ALL_PHYSICAL_INTERFACE
            settings["networkInterface"] = ALL_PHYSICAL_INTERFACE
        app.telemetry.set_network_interface(saved_nic)

        snap = app.telemetry.get_snapshot(allow_lazy_sample=False)
        battery = app.psutil.sensors_battery()
        gpu_ok = snap.gpu_available if snap.warmed_up else (app.get_gpu_load() is not None)
        return {
            "app_version": APP_VERSION,
            "settings": settings,
            "presets": _storage.get_presets(data_dir),
            "profiles": _storage.get_profiles(data_dir),
            "autostart": _power.get_autostart(winreg_mod=app.winreg),
            "existing_schedule": self.restore_persisted_schedule(),
            "network_interfaces": nics,
            "capabilities": {
                "gpu_available": bool(gpu_ok),
                "battery_available": battery is not None,
                "hibernate_allowed": bool(app.is_hibernate_allowed()),
            },
        }

    def schedule_task(self, config):
        app = self._app
        tr = app._tr
        if not isinstance(config, dict):
            return {"status": "error", "message": "Invalid schedule configuration."}

        action = config.get("action", "hibernate")
        mode = config.get("mode", "timer")
        prevent = bool(config.get("prevent_sleep", True))
        minutes = config.get("minutes", 0)
        smart_type = config.get("smart_type", "network")
        smart_threshold = config.get("smart_threshold", 50)
        smart_duration = config.get("smart_duration", 5)
        fade_out = bool(config.get("fade_out", False))
        wake_time = str(config.get("wake_time") or "")
        target_clock = str(config.get("target_clock") or "")
        grace_seconds = config.get("grace_seconds", 0)
        smart_extra = config.get("smart_extra")
        fade_duration_minutes = config.get("fade_duration_minutes", 5)
        dry_run_opt = config.get("dry_run", None)

        if action not in VALID_ACTIONS:
            return {"status": "error", "message": tr("err_invalid_action", action=action)}
        if mode not in VALID_MODES:
            return {"status": "error", "message": tr("err_invalid_mode", mode=mode)}
        if action == "hibernate" and not app.is_hibernate_allowed():
            return {"status": "error", "message": tr("err_hib_disabled")}

        try:
            grace_sec = int(grace_seconds or 0)
        except (ValueError, TypeError):
            return {"status": "error", "message": tr("err_grace_invalid")}
        if grace_sec < 0 or grace_sec > 300:
            return {"status": "error", "message": tr("err_grace_range")}

        try:
            fade_mins = max(1, min(30, int(fade_duration_minutes or 5)))
        except (ValueError, TypeError):
            fade_mins = 5

        minutes_int = 0
        target_dt_override = None
        smart_cfg = {}

        if mode == "timer":
            if target_clock.strip():
                target_dt_override = app.parse_wake_time(target_clock.strip())
                if target_dt_override is None:
                    return {"status": "error", "message": tr("err_clock_invalid")}
            else:
                try:
                    minutes_int = int(minutes)
                except (ValueError, TypeError):
                    return {"status": "error", "message": tr("err_mins_int")}
                if minutes_int < 1 or minutes_int > 10080:
                    return {"status": "error", "message": tr("err_mins_range")}
        else:
            smart_cfg, err_msg = self._build_smart_config(smart_type, smart_threshold, smart_duration, smart_extra)
            if err_msg:
                return {"status": "error", "message": err_msg}

        if wake_time and app.parse_wake_time(wake_time) is None:
            return {"status": "error", "message": tr("err_wake_invalid")}

        is_dry_run = (
            bool(_storage.get_setting(app.get_data_dir(), "dryRun", False))
            if dry_run_opt is None
            else bool(dry_run_opt)
        )

        with app.state_lock:
            if app.state.is_active:
                return {"status": "error", "message": tr("err_already_active")}

            extra_cfg = {
                "fade_out": fade_out,
                "fade_duration_minutes": fade_mins,
                "wake_time": wake_time,
                "target_clock": target_clock.strip(),
                "grace_seconds": grace_sec,
                "dry_run": is_dry_run,
            }

            if mode == "timer":
                now = datetime.now()
                if target_dt_override is not None:
                    target_dt = target_dt_override
                    total_dur = max(1, int((target_dt_override - now).total_seconds()))
                else:
                    target_dt = now + timedelta(minutes=minutes_int)
                    total_dur = minutes_int * 60
                app.state.arm_timer(
                    action=action,
                    target_time=target_dt,
                    total_duration=total_dur,
                    prevent_sleep=prevent,
                    extra_config=extra_cfg,
                    grace_seconds=grace_sec,
                    dry_run=is_dry_run,
                    now=now,
                )
                tt_str = app.state.target_time.isoformat()
            else:
                app.state.start_monitoring(
                    action=action,
                    smart_config=smart_cfg,
                    prevent_sleep=prevent,
                    extra_config=extra_cfg,
                    grace_seconds=grace_sec,
                    dry_run=is_dry_run,
                )
                tt_str = None

            total_dur_ret = app.state.total_duration
            target_hm = app.state.target_time.strftime("%H:%M") if app.state.target_time else ""

            if mode == "timer":
                try:
                    _storage.write_schedule(app.get_data_dir(), {
                        "action": app.state.current_action,
                        "target_time": tt_str,
                        "total_duration": app.state.total_duration,
                        "prevent_sleep": app.state.prevent_sleep_flag,
                        "mode": app.state.current_mode,
                        "smart_config": {},
                        "extra_config": app.state.extra_config,
                    })
                except Exception as e:
                    logger.warning("Failed persisting schedule.json: %s", e)
            else:
                _storage.delete_schedule(app.get_data_dir())

        action_label = app._act_lbl(action)
        if mode == "timer":
            history_msg = tr("hist_schedule_timer", action=action_label, time=target_hm)
        elif smart_type == "process":
            history_msg = tr("hist_schedule_proc", action=action_label, proc=smart_cfg.get("process_name", ""))
        else:
            history_msg = tr("hist_schedule_smart", action=action_label, stype=smart_type)
        activity_history.add_history(history_msg, "schedule", action)
        logger.info("Scheduled: %s (dry_run=%s)", history_msg, is_dry_run)
        app._mark_state_dirty()
        return {
            "status": "success",
            "target_time": tt_str,
            "total_duration": total_dur_ret,
            "dry_run": is_dry_run,
        }

    def cancel_task(self):
        self._app._clear_schedule(keep_wake_timer=False, log_cancel=True, reason="cancelled")
        return {"status": "success"}

    def snooze_task(self, extra_minutes=15):
        app = self._app
        tr = app._tr
        try:
            mins = int(extra_minutes)
        except (ValueError, TypeError):
            return {"status": "error", "message": tr("err_snooze_invalid")}
        if mins < 1 or mins > 1440:
            return {"status": "error", "message": tr("err_snooze_range")}

        with app.state_lock:
            if not app.state.is_active:
                return {"status": "error", "message": tr("err_snooze_none")}
            now = datetime.now()
            res = app.state.snooze(mins, now=now)
            if not res.get("ok"):
                return {"status": "error", "message": tr("err_snooze_none")}

            was_grace_snooze = res["was_grace"]
            mode = res["mode"]
            action = app.state.current_action

            if mode == "smart":
                snooze_until = res["snooze_until"]
                until_hm = snooze_until.strftime("%H:%M")
                _storage.delete_schedule(app.get_data_dir())
                ret_payload = {
                    "status": "success",
                    "mode": "smart",
                    "snooze_until": snooze_until.isoformat(),
                    "action": action,
                }
            else:
                new_target = res["target_time"]
                tt_str = new_target.isoformat()
                total_dur = res["total_duration"]
                until_hm = new_target.strftime("%H:%M")
                try:
                    _storage.write_schedule(app.get_data_dir(), {
                        "action": app.state.current_action,
                        "target_time": tt_str,
                        "total_duration": app.state.total_duration,
                        "prevent_sleep": app.state.prevent_sleep_flag,
                        "mode": "timer",
                        "smart_config": {},
                        "extra_config": app.state.extra_config,
                    })
                except Exception as e:
                    logger.warning("Failed persisting snoozed schedule.json: %s", e)
                ret_payload = {
                    "status": "success",
                    "mode": "timer",
                    "target_time": tt_str,
                    "total_duration": total_dur,
                    "action": action,
                }

        if was_grace_snooze:
            app._restore_topmost_preference()
        activity_history.add_history(tr("hist_snooze", mins=mins, time=until_hm), "schedule", action)
        logger.info("Schedule snoozed +%dm (%s) until %s", mins, mode, until_hm)
        app._mark_state_dirty()
        return ret_payload

    def execute_grace_now(self):
        app = self._app
        with app.state_lock:
            if app.state.request_grace_execute_now():
                return {"status": "success"}
        return {"status": "error", "message": app._tr("err_grace_inactive")}

    def get_state(self):
        with self._app.state_lock:
            return self._app.state.to_client_state()

    def get_telemetry(self, sensor_type="network", extra=""):
        return self._app.telemetry.get_live_sensor_view(sensor_type=sensor_type, extra=extra)

    def list_network_interfaces(self):
        return _list_network_interfaces(psutil_mod=self._app.psutil)

    def list_running_processes(self):
        return _get_running_processes(psutil_mod=self._app.psutil)

    def update_settings(self, patch):
        app = self._app
        if not isinstance(patch, dict):
            return {"status": "error", "message": "Invalid settings patch."}
        data_dir = app.get_data_dir()
        updated = []
        for k, v in patch.items():
            if not isinstance(k, str) or len(k) > 64:
                continue
            if k == "autostart":
                res = _power.set_autostart(bool(v), app.__file__, winreg_mod=app.winreg)
                if res.get("status") != "success":
                    return res
                updated.append("autostart")
                continue
            if k == "exitAfterAction":
                v = bool(v)
            if _storage.save_setting(data_dir, k, v):
                updated.append(k)
                if k == "isTopmost":
                    _window.set_topmost(bool(v))
                elif k == "language" and app.tray_controller is not None:
                    app.tray_controller.refresh_menu()
                elif k == "networkInterface":
                    app.telemetry.set_network_interface(v)
                elif k == "dryRun":
                    is_dry = bool(v)
                    with app.state_lock:
                        if app.state.is_active and app.state.phase.value in ("armed", "monitoring", "grace"):
                            app.state.dry_run = is_dry
                            app.state.extra_config["dry_run"] = is_dry
                            if app.state.current_mode == "timer" and app.state.target_time:
                                try:
                                    _storage.write_schedule(data_dir, {
                                        "action": app.state.current_action,
                                        "target_time": app.state.target_time.isoformat(),
                                        "total_duration": app.state.total_duration,
                                        "prevent_sleep": app.state.prevent_sleep_flag,
                                        "mode": app.state.current_mode,
                                        "smart_config": {},
                                        "extra_config": app.state.extra_config,
                                    })
                                except Exception as e:
                                    logger.warning("Failed updating dry_run in schedule.json: %s", e)
                    app._mark_state_dirty()
        return {
            "status": "success",
            "updated": updated,
            "autostart": _power.get_autostart(winreg_mod=app.winreg),
        }

    def mutate_presets(self, op, minutes=None):
        data_dir = self._app.get_data_dir()
        try:
            mins = int(minutes)
        except (ValueError, TypeError):
            return {"status": "error", "message": "Invalid preset minutes."}
        if op == "add":
            if mins < 1 or mins > 10080:
                return {"status": "error", "message": "Preset out of range."}
            presets = _storage.add_preset(data_dir, mins)
        elif op == "remove":
            presets = _storage.remove_preset(data_dir, mins)
        else:
            return {"status": "error", "message": f"Unknown preset op: {op}"}
        return {"status": "success", "presets": presets}

    def mutate_profile(self, op, data=None):
        data_dir = self._app.get_data_dir()
        if op == "save":
            res = _storage.save_profile(data_dir, data)
            if res is None:
                return {"status": "error", "message": self._app._tr("err_routine_name")}
            return {"status": "success", "profiles": res}
        if op == "delete":
            res = _storage.delete_profile(data_dir, data)
            return {"status": "success", "profiles": res}
        return {"status": "error", "message": f"Unknown profile op: {op}"}

    def backup_data(self, op, payload=None):
        app = self._app
        data_dir = app.get_data_dir()
        if op == "export":
            return {
                "app": "AetherSleep",
                "app_version": APP_VERSION,
                "version": 1,
                "exported_at": datetime.now().isoformat(timespec="seconds"),
                "settings": _storage.get_all_settings(data_dir),
                "presets": _storage.get_presets(data_dir),
                "profiles": _storage.get_profiles(data_dir),
            }
        if op == "import":
            if not isinstance(payload, dict):
                return {"status": "error", "message": "Invalid backup file format."}
            try:
                settings_in = payload.get("settings")
                if isinstance(settings_in, dict):
                    for k, v in settings_in.items():
                        if isinstance(k, str) and len(k) <= 64:
                            _storage.save_setting(data_dir, k, v)
                presets_in = payload.get("presets")
                if isinstance(presets_in, list):
                    clean_presets = sorted(
                        {int(x) for x in presets_in if isinstance(x, (int, float)) and 1 <= int(x) <= 10080}
                    )
                    if clean_presets:
                        atomic_write_json(_storage.get_presets_file(data_dir), clean_presets[:20])
                profiles_in = payload.get("profiles")
                if isinstance(profiles_in, list):
                    for prof in profiles_in[:12]:
                        if isinstance(prof, dict):
                            _storage.save_profile(data_dir, prof)
                if app.tray_controller is not None:
                    app.tray_controller.refresh_menu()
                return {"status": "success", "bootstrap": self.get_bootstrap()}
            except Exception as e:
                logger.warning("backup_data(import) failed: %s", e)
                return {"status": "error", "message": str(e)}
        if op == "reset":
            _storage.reset_settings_and_presets(data_dir)
            app.telemetry.set_network_interface(ALL_PHYSICAL_INTERFACE)
            app._restore_topmost_preference()
            if app.tray_controller is not None:
                app.tray_controller.refresh_menu()
            return {"status": "success", "bootstrap": self.get_bootstrap()}
        return {"status": "error", "message": f"Unknown backup op: {op}"}

    def get_insights(self, op="load", reset_stats=False):
        if op == "clear":
            ok = activity_history.clear_history(reset_stats=bool(reset_stats))
            return {"status": "success" if ok else "error"}
        return {
            "history": activity_history.get_history(),
            "stats": activity_history.get_stats(),
        }

    def get_diagnostics(self, force_refresh=False):
        app = self._app
        gpu_ok = app.get_gpu_load() is not None
        has_bat = app.psutil.sensors_battery() is not None
        return _power.get_power_diagnostics(
            gpu_available=gpu_ok,
            has_battery=has_bat,
            force_refresh=bool(force_refresh),
        )

    def window_action(self, op, payload=None):
        if op == "minimize":
            _window.minimize_window()
            return {"status": "success"}
        if op == "open_url":
            target = str(payload or "").strip()
            base = f"https://github.com/{GITHUB_REPO}"
            if target != base and not target.startswith(base + "/"):
                return {"status": "error", "message": "URL not allowed"}
            try:
                webbrowser.open(target)
                return {"status": "success"}
            except Exception as e:
                return {"status": "error", "message": str(e)}
        if op == "check_updates":
            api_url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
            releases_url = f"https://github.com/{GITHUB_REPO}/releases"
            req = urllib.request.Request(
                api_url,
                headers={
                    "User-Agent": f"AetherSleep/{APP_VERSION}",
                    "Accept": "application/vnd.github+json",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=4) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                latest_tag = str(data.get("tag_name") or APP_VERSION)
                latest_ver = latest_tag.lstrip("vV") or APP_VERSION
                html_url = str(data.get("html_url") or releases_url)
                return {
                    "status": "ok",
                    "current_version": APP_VERSION,
                    "latest_version": latest_ver,
                    "update_available": parse_semver(latest_tag) > parse_semver(APP_VERSION),
                    "release_url": html_url,
                }
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return {
                        "status": "ok",
                        "current_version": APP_VERSION,
                        "latest_version": APP_VERSION,
                        "update_available": False,
                        "release_url": releases_url,
                    }
                return {"status": "error", "current_version": APP_VERSION, "message": str(e)}
            except Exception as e:
                return {"status": "error", "current_version": APP_VERSION, "message": str(e)}
        return {"status": "error", "message": f"Unknown window op: {op}"}


def register_ipc(eel_mod, ipc):
    """Expose the 16 lean IPC endpoints on Eel."""
    endpoints = (
        "get_bootstrap",
        "schedule_task",
        "cancel_task",
        "snooze_task",
        "execute_grace_now",
        "get_state",
        "get_telemetry",
        "list_network_interfaces",
        "list_running_processes",
        "update_settings",
        "mutate_presets",
        "mutate_profile",
        "backup_data",
        "get_insights",
        "get_diagnostics",
        "window_action",
    )
    for name in endpoints:
        fn = getattr(ipc, name)
        eel_mod.expose(fn)
    return endpoints
