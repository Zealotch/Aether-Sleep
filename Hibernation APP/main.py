"""Aether Sleep — Smart Windows Power Automation Orchestrator."""

import ctypes
from datetime import datetime
import logging
import os
import sys
import threading
import time
import winreg

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

import eel
import psutil

import activity_history
from core.config import (
    ACTION_LABELS,
    AUTOSTART_VALUE_NAME,
    VALID_ACTIONS,
    get_data_dir as _default_get_data_dir,
    get_resource_dir,
    install_exception_hooks,
    logger,
)
install_exception_hooks()
from core import i18n as _i18n
from core.ipc import AetherIPC, register_ipc
from core import monitors as _monitors
from core import power as _power
from core.state_machine import (
    MONITORING_TICK_GAP_RESET_SECS,
    STALE_EXPIRY_THRESHOLD_SECS,
    SchedulerPhase,
    SchedulerStateMachine,
)
from core import storage as _storage
from core.telemetry import (
    ALL_PHYSICAL_INTERFACE,
    TelemetryCollector,
    find_matching_processes as _exact_find_matching_processes,
)
from core import window as _window
from core.tray import TrayController


def _get_lang():
    return _storage.get_setting(get_data_dir(), "language", "en") or "en"


def _tr(key, **kwargs):
    return _i18n.tr(_get_lang(), key, **kwargs)


def _act_lbl(action):
    return _i18n.action_label(_get_lang(), action) or ACTION_LABELS.get(action, str(action).upper())


def get_data_dir():
    return _default_get_data_dir()


def get_schedule_file():
    return _storage.get_schedule_file(get_data_dir())


_notify_seq = 0


def show_notification(title, message):
    global _notify_seq
    _notify_seq += 1
    _window.show_notification(title, message, data_dir_fn=get_data_dir)


def get_gpu_load():
    return _monitors.get_gpu_load()


def _find_matching_processes(target_spec):
    return _exact_find_matching_processes(target_spec, psutil_mod=psutil)


def is_hibernate_allowed():
    return _power.is_hibernate_allowed()


def prevent_sleep(enable=True):
    _power.prevent_sleep(enable)


def execute_os_action(action):
    return _power.execute_os_action(action, notify_fn=show_notification, lang=_get_lang())


def parse_wake_time(time_str):
    return _power.parse_wake_time(time_str)


def show_window():
    _window.show_window(eel)


def close_app_window():
    return _window.close_app_window()


state = SchedulerStateMachine()
state_lock = threading.Lock()
shutdown_event = threading.Event()
_state_dirty = threading.Event()
_show_requested = threading.Event()
_suppress_close_shutdown = threading.Event()
_close_shutdown_timer = None
_close_timer_lock = threading.Lock()
wake_timer_handle = None
_monotonic = time.monotonic
telemetry = TelemetryCollector(
    psutil_fn=lambda: psutil,
    gpu_fn=lambda: get_gpu_load(),
    proc_fn=lambda s: _find_matching_processes(s),
    monotonic_fn=lambda: _monotonic(),
)
tray_controller = None
single_instance = None


def request_show_window():
    _show_requested.set()


def _close_wake_timer_unlocked():
    global wake_timer_handle
    if wake_timer_handle:
        try:
            ctypes.windll.kernel32.CancelWaitableTimer(wake_timer_handle)
            ctypes.windll.kernel32.CloseHandle(wake_timer_handle)
        except Exception as e:
            logger.warning("Failed closing wake timer handle: %s", e)
        wake_timer_handle = None


def set_wake_timer(target_datetime):
    global wake_timer_handle
    try:
        kernel32 = ctypes.windll.kernel32
        with state_lock:
            _close_wake_timer_unlocked()
            timer = kernel32.CreateWaitableTimerW(None, True, "AetherSleepWakeTimer")
            if not timer:
                logger.error("CreateWaitableTimerW failed: %s", ctypes.WinError())
                return False

            diff_seconds = (target_datetime - datetime.now()).total_seconds()
            if diff_seconds <= 0:
                kernel32.CloseHandle(timer)
                return False

            delay = ctypes.c_longlong(int(-diff_seconds * 10000000))
            ok = kernel32.SetWaitableTimer(timer, ctypes.byref(delay), 0, None, None, True)
            if not ok:
                logger.error("SetWaitableTimer failed: %s", ctypes.WinError())
                kernel32.CloseHandle(timer)
                return False
            wake_timer_handle = timer
            return True
    except Exception as e:
        logger.error("Error setting wake timer: %s", e)
        return False


def _restore_topmost_preference():
    if "--test" in sys.argv:
        return
    try:
        _window.set_topmost(bool(_storage.get_setting(get_data_dir(), "isTopmost", False)))
    except Exception:
        pass


def _mark_state_dirty():
    """Thread-safe signal consumed strictly by the main gevent loop to push WebSocket updates."""
    _state_dirty.set()


def _flush_dirty_state_on_main_thread():
    """Must ONLY be called on the main gevent thread (never from background OS threads)."""
    if not _state_dirty.is_set():
        return False
    _state_dirty.clear()
    try:
        if getattr(eel, "_websockets", None) and len(eel._websockets) > 0:
            fn = getattr(eel, "on_backend_state", None)
            if callable(fn):
                fn(ipc.get_state())()
                return True
    except Exception:
        pass
    return False


def _clear_schedule(keep_wake_timer=False, log_cancel=True, reason="cancelled"):
    with state_lock:
        if tray_controller is not None:
            tray_controller.set_title("Aether Sleep")
        was_scheduled, was_grace = state.abort(reason=reason)
        if not keep_wake_timer:
            _close_wake_timer_unlocked()
        _storage.delete_schedule(get_data_dir())

    if was_grace:
        _restore_topmost_preference()

    if log_cancel and was_scheduled:
        activity_history.add_history(_tr("hist_cancel"), "cancel")
        logger.info("Schedule aborted (%s)", reason)
    _mark_state_dirty()


def request_shutdown():
    shutdown_event.set()
    if tray_controller is not None:
        tray_controller.stop()
    if single_instance is not None:
        single_instance.signal_event()


def wait_for_wake_timer(handle, target_dt=None):
    """Wait until the Windows waitable wake timer signals (or shutdown_event is set)."""
    if not handle:
        return True
    kernel32 = ctypes.windll.kernel32
    WAIT_OBJECT_0 = 0x00000000
    WAIT_TIMEOUT = 0x00000102
    while not shutdown_event.is_set():
        res = kernel32.WaitForSingleObject(handle, 500)
        if res == WAIT_OBJECT_0:
            return True
        if res != WAIT_TIMEOUT:
            return False
        if target_dt is not None and datetime.now() >= target_dt:
            return True
    return False


def _flush_logs():
    for handler in logger.handlers:
        try:
            handler.flush()
        except Exception:
            pass


def handle_window_close(page, sockets, delay_secs=1.5):
    """Safe Eel close_callback: avoids killing backend on page reload, active execution, or pending Auto-Wake."""
    global _close_shutdown_timer
    if _storage.get_setting(get_data_dir(), "minimizeTray", True):
        return
    if _suppress_close_shutdown.is_set():
        logger.info("Window closed while teardown/auto-wake suppression is active; keeping backend alive")
        return
    with state_lock:
        if state.phase == SchedulerPhase.EXECUTING or wake_timer_handle is not None:
            logger.info("Window closed during execution/auto-wake; keeping backend alive")
            return

    def _deferred_check():
        if shutdown_event.is_set() or _suppress_close_shutdown.is_set():
            return
        if _storage.get_setting(get_data_dir(), "minimizeTray", True):
            return
        with state_lock:
            if state.phase == SchedulerPhase.EXECUTING or wake_timer_handle is not None:
                return
        ws_list = getattr(eel, "_websockets", None) or []
        if len(ws_list) == 0:
            logger.info("UI window closed with minimizeTray=False; requesting clean shutdown")
            request_shutdown()

    with _close_timer_lock:
        if _close_shutdown_timer is not None:
            _close_shutdown_timer.cancel()
        if delay_secs <= 0:
            _close_shutdown_timer = None
            _deferred_check()
        else:
            timer = threading.Timer(delay_secs, _deferred_check)
            timer.daemon = True
            _close_shutdown_timer = timer
            timer.start()


def cleanup_resources():
    global _close_shutdown_timer
    with _close_timer_lock:
        if _close_shutdown_timer is not None:
            _close_shutdown_timer.cancel()
            _close_shutdown_timer = None
    _suppress_close_shutdown.clear()
    telemetry.set_monitoring_active(False)
    with state_lock:
        _close_wake_timer_unlocked()
    _monitors.close_gpu_monitor()
    if tray_controller is not None:
        tray_controller.stop()
    if single_instance is not None:
        single_instance.close()


# --- Lean IPC Controller ---

ipc = AetherIPC(sys.modules[__name__])
register_ipc(eel, ipc)


# --- Tray Action Handlers ---

def tray_quick_start(minutes, action):
    with state_lock:
        already_active = state.is_active
    if already_active:
        show_notification(_tr("notif_already_title"), _tr("notif_already_body"))
        return
    data_dir = get_data_dir()
    grace_on = _storage.get_setting(data_dir, "gracePeriod", True)
    grace_sec = max(15, min(60, int(_storage.get_setting(data_dir, "graceSeconds", 30) or 30))) if grace_on else 0
    fade_on = bool(_storage.get_setting(data_dir, "fadeOut", False))
    fade_mins = max(1, min(30, int(_storage.get_setting(data_dir, "fadeDurationMinutes", 5) or 5)))
    res = ipc.schedule_task({
        "minutes": minutes,
        "action": action,
        "prevent_sleep": True,
        "mode": "timer",
        "fade_out": fade_on,
        "grace_seconds": grace_sec,
        "fade_duration_minutes": fade_mins,
    })
    if res.get("status") == "success":
        show_notification(_tr("notif_qs_active_title"), _tr("notif_qs_active_body", action=_act_lbl(action), mins=minutes))
    else:
        show_notification(_tr("notif_qs_fail_title"), res.get("message", "Failed to start schedule."))


def tray_snooze():
    res = ipc.snooze_task(15)
    if res.get("status") == "success":
        show_notification(_tr("notif_snooze_title"), _tr("notif_snooze_body"))
    else:
        show_notification(_tr("notif_info_title"), res.get("message", _tr("notif_no_active")))


def tray_cancel_schedule():
    if state.is_active:
        ipc.cancel_task()
        show_notification(_tr("notif_cancel_title"), _tr("notif_cancel_body"))
    else:
        show_notification(_tr("notif_info_title"), _tr("notif_no_active"))


# --- Background Timer Loop (Single Source of Truth) ---

def _evaluate_smart_sensors(smart_config, snap):
    if not snap.warmed_up:
        return False, 0.0, "WARMUP"

    stype = smart_config.get("type", "unknown")
    thresh = float(smart_config.get("threshold", 15))
    is_idle = False
    current_val = 0.0
    summary_str = ""

    if stype == "cpu":
        current_val = float(snap.cpu_avg)
        is_idle = current_val < thresh
    elif stype == "gpu":
        if snap.gpu_available and snap.gpu_avg is not None:
            current_val = float(snap.gpu_avg)
            is_idle = current_val < thresh
        else:
            current_val = 0.0
            is_idle = False
    elif stype == "network":
        if not snap.interface_available:
            return False, 0.0, f"NIC '{snap.net_interface}' unavailable"
        current_val = float(snap.net_avg_kbps)
        is_idle = current_val < thresh
    elif stype == "battery":
        current_val = float(snap.battery_percent) if snap.battery_available and snap.battery_percent is not None else 100.0
        is_idle = bool(snap.battery_available and not snap.battery_plugged and current_val <= thresh)
    elif stype == "process":
        proc_spec = smart_config.get("process_name", "")
        matched = int(snap.process_count)
        current_val = float(matched)
        is_idle = matched == 0
        summary_str = f"{proc_spec}: {'ACTIVE (' + str(matched) + ')' if matched > 0 else 'DONE'}"
    elif stype == "combined":
        ccfg = smart_config.get("combined", {})
        checks = []
        parts = []
        if ccfg.get("use_cpu", True):
            c_val = float(snap.cpu_avg)
            checks.append(c_val < float(ccfg.get("cpu", 15)))
            parts.append(f"CPU {int(round(c_val))}%")
        if ccfg.get("use_gpu", True):
            if snap.gpu_available and snap.gpu_avg is not None:
                g_val = float(snap.gpu_avg)
                checks.append(g_val < float(ccfg.get("gpu", 15)))
                parts.append(f"GPU {int(round(g_val))}%")
            else:
                checks.append(False)
                parts.append("GPU N/A")
        if ccfg.get("use_network", True):
            if snap.interface_available:
                n_val = float(snap.net_avg_kbps)
                checks.append(n_val < float(ccfg.get("network", 50)))
                parts.append(f"NET {int(round(n_val))}KB/s")
            else:
                checks.append(False)
                parts.append("NET N/A")
        is_idle = bool(checks) and all(checks)
        ok_count = sum(1 for ok in checks if ok)
        current_val = round((ok_count / len(checks)) * 100.0, 1) if checks else 0.0
        summary_str = " | ".join(parts)

    return is_idle, current_val, summary_str


def background_timer_loop():
    audio_fade = _power.AudioFadeController()

    consecutive_idle_seconds = 0.0
    non_idle_seconds = 0.0
    last_smart_tick = None
    last_schedule_version = -1
    keep_awake_active = False

    def _set_tray_title(title):
        if tray_controller is not None:
            tray_controller.set_title(title)

    def trigger_action(action_to_exec, extra_cfg, is_dry_run=False):
        nonlocal keep_awake_active
        exit_after_action = bool(_storage.get_setting(get_data_dir(), "exitAfterAction", False))
        should_auto_exit = exit_after_action and action_to_exec in ("sleep", "hibernate")

        with state_lock:
            entered, _ = state.begin_executing()
            if not entered:
                return
            _set_tray_title("Aether Sleep")
            _storage.delete_schedule(get_data_dir())

        if keep_awake_active:
            prevent_sleep(False)
            keep_awake_active = False

        label = _act_lbl(action_to_exec)
        if is_dry_run:
            activity_history.add_history(f"DRY-RUN: {_tr('hist_execute', action=label)}", "execute", action_to_exec)
            logger.info("DRY-RUN: Simulated scheduled action: %s", action_to_exec)
            notif_msg = f"Simulated {label} — no OS power action executed."
            if should_auto_exit:
                logger.info("DRY-RUN: Would exit Aether Sleep after %s", action_to_exec)
                notif_msg = f"Simulated {label} — DRY-RUN: Would exit Aether Sleep after {action_to_exec}."
            show_notification("Aether Sleep (Dry-Run)", notif_msg)
            with state_lock:
                was_grace = state.finish_execution(True, dry_run=True)
            if was_grace:
                _restore_topmost_preference()
            audio_fade.restore()
            _mark_state_dirty()
            return

        if action_to_exec == "hibernate" and not is_hibernate_allowed():
            msg = _tr("notif_hib_unavail_body")
            logger.error("Preflight failed before %s: %s", action_to_exec, msg)
            show_notification(_tr("notif_hib_unavail_title"), msg)
            with state_lock:
                was_grace = state.finish_execution(False, dry_run=False)
            if was_grace:
                _restore_topmost_preference()
            audio_fade.restore()
            _mark_state_dirty()
            return

        has_wake_timer = False
        wake_target_dt = None
        my_wake_handle = None
        if action_to_exec in ("sleep", "hibernate") and extra_cfg.get("wake_time"):
            wake_target_dt = parse_wake_time(extra_cfg.get("wake_time"))
            if wake_target_dt:
                has_wake_timer = set_wake_timer(wake_target_dt)
                if has_wake_timer:
                    with state_lock:
                        my_wake_handle = wake_timer_handle

        activity_history.add_history(_tr("hist_execute", action=label), "execute", action_to_exec)
        logger.info(
            "Executing scheduled action: %s (auto_wake=%s, exit_after=%s)",
            action_to_exec,
            has_wake_timer,
            should_auto_exit,
        )
        _flush_logs()

        _mark_state_dirty()
        if should_auto_exit:
            _suppress_close_shutdown.set()
            close_app_window()
            if "--test" not in sys.argv:
                time.sleep(0.25)
        elif "--test" not in sys.argv and action_to_exec in ("hibernate", "sleep", "shutdown"):
            time.sleep(0.25)

        success = False
        notify_before = _notify_seq
        try:
            success = bool(execute_os_action(action_to_exec))
        except Exception as e:
            logger.error("Unhandled exception executing action %s: %s", action_to_exec, e)
            show_notification(_tr("notif_exec_fail_title"), _tr("notif_exec_fail_body", action=action_to_exec, err=e))
            success = False
        finally:
            defer_wake_exit = bool(success and should_auto_exit and has_wake_timer)
            if has_wake_timer and not defer_wake_exit:
                with state_lock:
                    _close_wake_timer_unlocked()
            with state_lock:
                was_grace = state.finish_execution(success, dry_run=False)
            if was_grace and not (success and should_auto_exit):
                _restore_topmost_preference()
            _mark_state_dirty()

        if not success:
            _suppress_close_shutdown.clear()
            logger.error("Scheduled action %s failed; safely returned to IDLE", action_to_exec)
            if should_auto_exit:
                logger.warning("Auto-exit aborted because %s failed", action_to_exec)
                if _notify_seq == notify_before:
                    show_notification(
                        _tr("notif_exec_fail_title"),
                        _tr("notif_exec_fail_body", action=action_to_exec, err="Action failed; auto-exit aborted."),
                    )
            audio_fade.restore()
            return

        if action_to_exec == "shutdown":
            _suppress_close_shutdown.clear()
            request_shutdown()
        elif defer_wake_exit:
            def _post_wake_exit_worker():
                try:
                    woke = wait_for_wake_timer(my_wake_handle, wake_target_dt)
                    audio_fade.restore(retry_on_resume=True)
                    with state_lock:
                        still_mine = wake_timer_handle == my_wake_handle
                        user_rearmed = state.is_active
                        if still_mine:
                            _close_wake_timer_unlocked()
                    _suppress_close_shutdown.clear()
                    if woke and still_mine and not user_rearmed and not shutdown_event.is_set():
                        logger.info("Auto-Wake completed; exiting Aether Sleep (exitAfterAction=True)")
                        _flush_logs()
                        request_shutdown()
                except Exception as exc:
                    _suppress_close_shutdown.clear()
                    logger.error("Post-wake auto-exit watcher failed: %s", exc)

            threading.Thread(target=_post_wake_exit_worker, daemon=True, name="PostWakeAutoExit").start()
        elif should_auto_exit:
            audio_fade.restore(retry_on_resume=False)
            _suppress_close_shutdown.clear()
            logger.info("Action %s succeeded; auto-exiting Aether Sleep (exitAfterAction=True)", action_to_exec)
            _flush_logs()
            request_shutdown()
        else:
            _suppress_close_shutdown.clear()
            audio_fade.restore(retry_on_resume=True)

    def begin_grace_or_execute(action_to_exec, extra_cfg, g_secs, is_dry_run=False):
        if g_secs > 0:
            with state_lock:
                entered = state.enter_grace()
            if entered:
                label = _act_lbl(action_to_exec)
                logger.info("Entering %ds grace period before %s (dry_run=%s)", g_secs, action_to_exec, is_dry_run)
                show_notification(
                    _tr("notif_grace_title", action=label, secs=g_secs),
                    _tr("notif_grace_body"),
                )
                if "--test" not in sys.argv:
                    try:
                        request_show_window()
                        _window.set_topmost(True)
                        _window.flash_window(6)
                    except Exception:
                        pass
                _mark_state_dirty()
            return
        trigger_action(action_to_exec, extra_cfg, is_dry_run=is_dry_run)

    try:
        while not shutdown_event.is_set():
            grace_wait = False
            try:
                with state_lock:
                    phase = state.phase
                    is_scheduled = state.is_active
                    should_keep_awake = state.should_keep_awake
                    target_time = state.target_time
                    current_action = state.current_action
                    notified_5min = state.notified_5min
                    notified_1min = state.notified_1min
                    schedule_version = state.schedule_version
                    grace_end_time = state.grace_end_time
                    grace_seconds = state.grace_seconds
                    grace_execute_now = state.grace_execute_now
                    monitoring_snooze_until = state.monitoring_snooze_until
                    is_dry_run = state.dry_run
                    extra_config = dict(state.extra_config) if state.extra_config else {}
                    smart_config = dict(state.smart_trigger_config) if state.smart_trigger_config else {}

                if should_keep_awake != keep_awake_active:
                    prevent_sleep(should_keep_awake)
                    keep_awake_active = should_keep_awake

                if is_scheduled:
                    if schedule_version != last_schedule_version:
                        last_schedule_version = schedule_version
                        consecutive_idle_seconds = 0.0
                        non_idle_seconds = 0.0
                        last_smart_tick = _monotonic()
                        nic_pref = smart_config.get("network_interface") or _storage.get_setting(
                            get_data_dir(), "networkInterface", ALL_PHYSICAL_INTERFACE
                        )
                        telemetry.set_network_interface(nic_pref)
                        telemetry.reset_buffers(warmup_now=(phase == SchedulerPhase.MONITORING))
                        audio_fade.restore()

                    telemetry.set_monitoring_active(
                        phase == SchedulerPhase.MONITORING and monitoring_snooze_until is None
                    )

                    if phase == SchedulerPhase.GRACE_COUNTDOWN and grace_end_time:
                        grace_wait = True
                        g_diff = (grace_end_time - datetime.now()).total_seconds()
                        label = _act_lbl(current_action)
                        _set_tray_title(f"{max(0, int(g_diff))}s - {label}")
                        if grace_execute_now or g_diff <= 0:
                            trigger_action(current_action, extra_config, is_dry_run=is_dry_run)
                    elif phase == SchedulerPhase.ARMED and target_time:
                        now = datetime.now()
                        diff = (target_time - now).total_seconds()
                        action_label = _act_lbl(current_action)

                        if diff < -STALE_EXPIRY_THRESHOLD_SECS:
                            logger.warning(
                                "Wake-after-stale-expiry guard triggered (expired %.1fs ago); aborting %s",
                                -diff,
                                current_action,
                            )
                            activity_history.add_history(
                                f"Schedule expired while PC was asleep — aborted ({action_label})",
                                "cancel",
                                current_action,
                            )
                            show_notification(
                                "Aether Sleep",
                                f"Scheduled {action_label} expired while PC was asleep and was safely aborted.",
                            )
                            _clear_schedule(keep_wake_timer=False, log_cancel=False, reason="stale_wake")
                            if keep_awake_active:
                                prevent_sleep(False)
                                keep_awake_active = False
                            if audio_fade.fade_started:
                                audio_fade.restore()
                            continue

                        if diff <= 300 and not notified_5min:
                            show_notification(_tr("notif_5m_title"), _tr("notif_5m_body", action=action_label))
                            with state_lock:
                                state.notified_5min = True
                        if diff <= 60 and not notified_1min:
                            show_notification(_tr("notif_1m_title"), _tr("notif_1m_body", action=action_label))
                            with state_lock:
                                state.notified_1min = True

                        total_secs = max(0, int(diff))
                        _set_tray_title(f"{total_secs // 60:02d}:{total_secs % 60:02d} · Aether Sleep")

                        if extra_config.get("fade_out"):
                            fade_secs = float(extra_config.get("fade_duration_minutes", 5) or 5) * 60.0
                            audio_fade.step(now, diff, fade_duration_secs=fade_secs)

                        if diff <= 0:
                            begin_grace_or_execute(current_action, extra_config, grace_seconds, is_dry_run=is_dry_run)
                            if grace_seconds > 0:
                                grace_wait = True
                        elif diff <= 2.0:
                            grace_wait = True
                    elif phase == SchedulerPhase.MONITORING:
                        now_mono = _monotonic()
                        if monitoring_snooze_until is not None:
                            snooze_rem = (monitoring_snooze_until - datetime.now()).total_seconds()
                            if snooze_rem > 0:
                                consecutive_idle_seconds = 0.0
                                non_idle_seconds = 0.0
                                last_smart_tick = now_mono
                                rem_int = int(snooze_rem)
                                rem_fmt = f"{rem_int // 60:02d}:{rem_int % 60:02d}"
                                with state_lock:
                                    state.smart_consecutive_idle = 0
                                    state.smart_is_idle = False
                                    state.smart_summary = f"SNOOZE {rem_fmt}"
                                _set_tray_title(f"SNOOZE {rem_fmt} - Smart Trigger")
                                _mark_state_dirty()
                                continue
                            else:
                                with state_lock:
                                    state.monitoring_snooze_until = None
                                consecutive_idle_seconds = 0.0
                                non_idle_seconds = 0.0
                                last_smart_tick = now_mono
                                telemetry.reset_buffers(warmup_now=True)
                                continue

                        raw_dt = (now_mono - last_smart_tick) if last_smart_tick is not None else 1.0
                        last_smart_tick = now_mono

                        if raw_dt > MONITORING_TICK_GAP_RESET_SECS:
                            logger.info(
                                "Tick gap %.1fs detected in MONITORING — resetting idle timer & rolling buffers",
                                raw_dt,
                            )
                            consecutive_idle_seconds = 0.0
                            non_idle_seconds = 0.0
                            telemetry.reset_buffers(warmup_now=True)
                            with state_lock:
                                state.smart_consecutive_idle = 0
                                state.smart_is_idle = False
                            _mark_state_dirty()
                            continue

                        dt = max(0.05, min(raw_dt, MONITORING_TICK_GAP_RESET_SECS))
                        stype = smart_config.get("type", "unknown")
                        dur = float(smart_config.get("duration", 300))
                        proc_spec = smart_config.get("process_name", "") if stype == "process" else ""
                        need_gpu = stype == "gpu" or (
                            stype == "combined" and bool(smart_config.get("combined", {}).get("use_gpu", True))
                        )
                        snap = telemetry.sample_once(dt=dt, process_spec=proc_spec, read_gpu=need_gpu)
                        is_idle, current_val, summary_str = _evaluate_smart_sensors(smart_config, snap)

                        if is_idle:
                            consecutive_idle_seconds += dt
                            non_idle_seconds = 0.0
                            if consecutive_idle_seconds >= dur:
                                begin_grace_or_execute(current_action, extra_config, grace_seconds, is_dry_run=is_dry_run)
                                if grace_seconds > 0:
                                    grace_wait = True
                                continue
                        else:
                            non_idle_seconds += dt
                            if non_idle_seconds > 5.0:
                                consecutive_idle_seconds = 0.0

                        idle_int = int(consecutive_idle_seconds)
                        with state_lock:
                            state.smart_current_value = current_val
                            state.smart_consecutive_idle = idle_int
                            state.smart_is_idle = is_idle
                            state.smart_summary = summary_str

                        tag = "IDLE" if is_idle else "BUSY"
                        idle_fmt = f"{idle_int // 60:02d}:{idle_int % 60:02d}/{int(dur) // 60:02d}:{int(dur) % 60:02d}"
                        if stype in ("process", "combined") and summary_str:
                            _set_tray_title(f"{summary_str} [{tag}] {idle_fmt}")
                        else:
                            unit = "KB/s" if stype == "network" else "%"
                            _set_tray_title(f"{stype.upper()} {int(current_val)}{unit} [{tag}] {idle_fmt}")
                    _mark_state_dirty()
                else:
                    telemetry.set_monitoring_active(False)
                    if audio_fade.fade_started:
                        audio_fade.restore()
                    consecutive_idle_seconds = 0.0
                    non_idle_seconds = 0.0
                    last_smart_tick = None
            except Exception as e:
                logger.exception("Error in background timer: %s", e)

            shutdown_event.wait(0.25 if grace_wait else 1.0)
    finally:
        if keep_awake_active:
            prevent_sleep(False)
            keep_awake_active = False
        audio_fade.restore()
        audio_fade.uninit_com()


def main():
    global tray_controller, single_instance

    single_instance = _window.SingleInstanceManager(shutdown_event, request_show_window)
    if not single_instance.acquire_or_signal_existing():
        sys.exit(0)
    single_instance.start_listener()

    eel.init(os.path.join(get_resource_dir(), "UI", "extracted"))
    ipc.restore_persisted_schedule()

    timer_thread = threading.Thread(target=background_timer_loop, daemon=True)
    timer_thread.start()

    tray_controller = TrayController(
        on_show=request_show_window,
        on_quick_start=tray_quick_start,
        on_snooze=tray_snooze,
        on_cancel=tray_cancel_schedule,
        on_exit=request_shutdown,
        get_lang=_get_lang,
    )
    tray_controller.start()

    def close_callback(page, sockets):
        handle_window_close(page, sockets)

    start_minimized = "--minimized" in sys.argv
    try:
        if start_minimized:
            eel.start("index.html", mode=None, port=0, size=(980, 680), block=False, close_callback=close_callback)
            eel._start_args["mode"] = "chrome"
            logger.info("Started minimized to system tray on port %s", eel._start_args.get("port"))
        else:
            eel.start("index.html", port=0, size=(980, 680), block=False, close_callback=close_callback)
            logger.info("Started UI on port %s", eel._start_args.get("port"))
    except Exception as e:
        logger.error("Failed to start Edge/Chrome: %s", e)

    try:
        while not shutdown_event.is_set():
            if _show_requested.is_set():
                _show_requested.clear()
                show_window()
            _flush_dirty_state_on_main_thread()
            eel.sleep(0.25)
    except KeyboardInterrupt:
        request_shutdown()
    finally:
        request_shutdown()
        timer_thread.join(timeout=2.5)
        cleanup_resources()
        logging.shutdown()
        os._exit(0)


if __name__ == "__main__":
    main()
