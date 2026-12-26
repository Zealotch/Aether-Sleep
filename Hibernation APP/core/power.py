"""Windows power control, execution state, wake timer helpers, autostart, and COM-safe audio fade."""

import ctypes
from ctypes import POINTER, wintypes
from datetime import datetime, timedelta
import os
import subprocess
import sys
import threading
import time
import winreg

from core.config import AUTOSTART_REG_PATH, AUTOSTART_VALUE_NAME, VALID_ACTIONS, logger
from core.i18n import tr

_pycaw_loaded = False
_comtypes_mod = None
_AudioUtilities = None
_IAudioEndpointVolume = None
_CLSCTX_ALL = None
PYCAW_AVAILABLE = True


def _ensure_pycaw():
    global _pycaw_loaded, _comtypes_mod, _AudioUtilities, _IAudioEndpointVolume, _CLSCTX_ALL, PYCAW_AVAILABLE
    if _pycaw_loaded:
        return PYCAW_AVAILABLE
    _pycaw_loaded = True
    try:
        import comtypes as _ct
        from comtypes import CLSCTX_ALL as _cls
        from pycaw.pycaw import AudioUtilities as _au, IAudioEndpointVolume as _iav

        _comtypes_mod = _ct
        _CLSCTX_ALL = _cls
        _AudioUtilities = _au
        _IAudioEndpointVolume = _iav
        PYCAW_AVAILABLE = True
    except ImportError:
        PYCAW_AVAILABLE = False
    return PYCAW_AVAILABLE

ctypes.windll.kernel32.SetThreadExecutionState.argtypes = [ctypes.c_uint32]
ctypes.windll.kernel32.SetThreadExecutionState.restype = ctypes.c_uint32

_powrprof = ctypes.windll.powrprof
_powrprof.SetSuspendState.argtypes = [wintypes.BOOL, wintypes.BOOL, wintypes.BOOL]
_powrprof.SetSuspendState.restype = wintypes.BOOL
_powrprof.IsPwrHibernateAllowed.argtypes = []
_powrprof.IsPwrHibernateAllowed.restype = wintypes.BOOL


def is_hibernate_allowed():
    try:
        return bool(_powrprof.IsPwrHibernateAllowed())
    except Exception:
        return True


_diag_cache = None
_diag_cache_time = 0.0


def get_power_diagnostics(gpu_available=None, has_battery=None, force_refresh=False):
    """Collect Windows power policy diagnostics (Hibernate, S3/S0 Modern Standby, GPU, Battery)."""
    global _diag_cache, _diag_cache_time
    now = time.monotonic()
    if not force_refresh and _diag_cache is not None and (now - _diag_cache_time) < 15.0:
        return _diag_cache

    hib_ok = is_hibernate_allowed()
    s3_ok = False
    s0_modern = False
    fast_startup = False
    raw_states = ""
    try:
        res = subprocess.run(
            ["powercfg", "/a"],
            capture_output=True,
            text=True,
            timeout=2.0,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        raw_states = (res.stdout or "") + "\n" + (res.stderr or "")
        available_section = raw_states.split("not available")[0].lower()
        s3_ok = "standby (s3)" in available_section
        s0_modern = "standby (s0 low power idle)" in available_section
        fast_startup = "fast startup" in available_section
    except Exception as e:
        logger.debug("powercfg /a diagnostics failed: %s", e)

    items = [
        {
            "id": "hibernate",
            "label_key": "diag_lbl_hibernate",
            "detail_key": "diag_hib_ok" if hib_ok else "diag_hib_off",
            "label": "Windows Hibernate",
            "ok": hib_ok,
            "detail": "Enabled and ready to use." if hib_ok else "Disabled in Windows. Run 'powercfg /h on' as Admin.",
            "fix_cmd": "" if hib_ok else "powercfg /h on",
        },
        {
            "id": "sleep_mode",
            "label_key": "diag_lbl_sleep",
            "detail_key": "diag_sleep_s3" if s3_ok else ("diag_sleep_s0" if s0_modern else "diag_sleep_unknown"),
            "label": "System Sleep Mode",
            "ok": s3_ok or s0_modern,
            "detail": (
                "Classic Standby (S3) available — very stable."
                if s3_ok
                else (
                    "Modern Standby (S0ix) active — Windows may self-wake for updates/USB."
                    if s0_modern
                    else "Sleep state could not be detected."
                )
            ),
            "fix_cmd": "powercfg /devicequery wake_armed" if s0_modern else "",
        },
        {
            "id": "fast_startup",
            "label_key": "diag_lbl_fast_startup",
            "detail_key": "diag_fast_on" if fast_startup else "diag_fast_off",
            "label": "Fast Startup",
            "ok": True,
            "detail": "Enabled (shutdown uses hybrid hibernation)." if fast_startup else "Disabled (full cold shutdown).",
            "fix_cmd": "",
        },
    ]
    if gpu_available is not None:
        items.append(
            {
                "id": "gpu_sensor",
                "label_key": "diag_lbl_gpu",
                "detail_key": "diag_gpu_ok" if gpu_available else "diag_gpu_off",
                "label": "GPU Sensor (PDH)",
                "ok": bool(gpu_available),
                "detail": "Detected & synced with Windows Task Manager." if gpu_available else "GPU performance counters unavailable on this device.",
                "fix_cmd": "",
            }
        )
    if has_battery is not None:
        items.append(
            {
                "id": "battery",
                "label_key": "diag_lbl_battery",
                "detail_key": "diag_bat_ok" if has_battery else "diag_bat_desktop",
                "label": "Battery Sensor",
                "ok": bool(has_battery),
                "detail": "Laptop battery detected." if has_battery else "Desktop PC (no battery) — Battery trigger auto-disabled.",
                "fix_cmd": "",
            }
        )

    _diag_cache = {
        "hibernate_allowed": hib_ok,
        "s3_sleep": s3_ok,
        "modern_standby": s0_modern,
        "fast_startup": fast_startup,
        "items": items,
    }
    _diag_cache_time = now
    return _diag_cache


def prevent_sleep(enable=True):
    """Must be called ONLY from the background_timer_loop thread."""
    ES_CONTINUOUS = 0x80000000
    ES_SYSTEM_REQUIRED = 0x00000001
    flags = (ES_CONTINUOUS | ES_SYSTEM_REQUIRED) if enable else ES_CONTINUOUS
    result = ctypes.windll.kernel32.SetThreadExecutionState(flags)
    if result == 0:
        logger.error("SetThreadExecutionState failed: %s", ctypes.WinError())


class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class _LUID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Luid", _LUID), ("Attributes", wintypes.DWORD)]


class _TOKEN_PRIVILEGES(ctypes.Structure):
    _fields_ = [("PrivilegeCount", wintypes.DWORD), ("Privileges", _LUID_AND_ATTRIBUTES * 1)]


def _enable_shutdown_privilege():
    """Enable SeShutdownPrivilege on current process token; logs Win32 error code on failure."""
    TOKEN_ADJUST_PRIVILEGES = 0x0020
    TOKEN_QUERY = 0x0008
    SE_PRIVILEGE_ENABLED = 0x00000002
    ERROR_NOT_ALL_ASSIGNED = 1300

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    h_token = wintypes.HANDLE()

    if not advapi32.OpenProcessToken(
        kernel32.GetCurrentProcess(),
        TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY,
        ctypes.byref(h_token),
    ):
        err = ctypes.get_last_error()
        logger.warning("OpenProcessToken failed for SeShutdownPrivilege (Win32 error=%s)", err)
        return False
    try:
        luid = _LUID()
        if not advapi32.LookupPrivilegeValueW(None, "SeShutdownPrivilege", ctypes.byref(luid)):
            err = ctypes.get_last_error()
            logger.warning("LookupPrivilegeValueW(SeShutdownPrivilege) failed (Win32 error=%s)", err)
            return False
        tp = _TOKEN_PRIVILEGES()
        tp.PrivilegeCount = 1
        tp.Privileges[0].Luid = luid
        tp.Privileges[0].Attributes = SE_PRIVILEGE_ENABLED
        ctypes.set_last_error(0)
        ok = advapi32.AdjustTokenPrivileges(h_token, False, ctypes.byref(tp), 0, None, None)
        err = ctypes.get_last_error()
        if not ok or err == ERROR_NOT_ALL_ASSIGNED:
            logger.warning("AdjustTokenPrivileges(SeShutdownPrivilege) failed (ok=%s, Win32 error=%s)", ok, err)
            return False
        return True
    finally:
        kernel32.CloseHandle(h_token)


def execute_os_action(action, notify_fn=None, lang="en"):
    if action not in VALID_ACTIONS:
        logger.error("Invalid OS action requested: %s", action)
        return False

    def _notify(title, msg):
        if notify_fn:
            notify_fn(title, msg)

    try:
        if action == "hibernate":
            if not is_hibernate_allowed():
                msg = tr(lang, "notif_hib_unavail_body")
                logger.error(msg)
                _notify(tr(lang, "notif_hib_unavail_title"), msg)
                return False
            try:
                res = subprocess.run(
                    ["shutdown", "/h"],
                    capture_output=True,
                    text=True,
                    timeout=5.0,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            except subprocess.TimeoutExpired:
                logger.info("shutdown /h returned after system resume (TimeoutExpired treated as success)")
                return True
            if res.returncode != 0:
                detail = (res.stderr or res.stdout or "").strip() or f"exit code {res.returncode}"
                logger.error("shutdown /h failed (rc=%s): %s", res.returncode, detail)
                _notify(tr(lang, "notif_exec_fail_title"), tr(lang, "notif_exec_fail_body", action=action, err=detail))
                return False
        elif action == "shutdown":
            res = subprocess.run(
                ["shutdown", "/s", "/t", "0"],
                capture_output=True,
                text=True,
                timeout=5.0,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if res.returncode != 0:
                detail = (res.stderr or res.stdout or "").strip() or f"exit code {res.returncode}"
                logger.error("shutdown /s /t 0 failed (rc=%s): %s", res.returncode, detail)
                _notify(tr(lang, "notif_exec_fail_title"), tr(lang, "notif_exec_fail_body", action=action, err=detail))
                return False
        elif action == "sleep":
            _enable_shutdown_privilege()
            res = _powrprof.SetSuspendState(False, False, False)
            if not res:
                err = ctypes.WinError()
                logger.error("SetSuspendState(sleep) failed: %s", err)
                _notify(tr(lang, "notif_exec_fail_title"), tr(lang, "notif_exec_fail_body", action=action, err=err))
                return False
        elif action == "lock":
            res = ctypes.windll.user32.LockWorkStation()
            if not res:
                err = ctypes.WinError()
                logger.error("LockWorkStation failed: %s", err)
                _notify(tr(lang, "notif_exec_fail_title"), tr(lang, "notif_exec_fail_body", action=action, err=err))
                return False
        elif action == "display_off":
            HWND_BROADCAST = 0xFFFF
            WM_SYSCOMMAND = 0x0112
            SC_MONITORPOWER = 0xF170
            res = ctypes.windll.user32.PostMessageW(HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, 2)
            if not res:
                err = ctypes.WinError()
                logger.error("PostMessageW(SC_MONITORPOWER) failed: %s", err)
                _notify(tr(lang, "notif_exec_fail_title"), tr(lang, "notif_exec_fail_body", action=action, err=err))
                return False
        return True
    except Exception as e:
        logger.error("Error executing action %s: %s", action, e)
        _notify(tr(lang, "notif_exec_fail_title"), tr(lang, "notif_exec_fail_body", action=action, err=e))
        return False


def parse_wake_time(time_str):
    if not time_str:
        return None
    try:
        hr, mn = map(int, time_str.split(":"))
        if not (0 <= hr <= 23 and 0 <= mn <= 59):
            return None
        now = datetime.now()
        target = now.replace(hour=hr, minute=mn, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        return target
    except Exception:
        return None


def build_autostart_command(script_path):
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    py_dir = os.path.dirname(sys.executable)
    pythonw = os.path.join(py_dir, "pythonw.exe")
    py_exe = pythonw if os.path.exists(pythonw) else sys.executable
    return f'"{py_exe}" "{os.path.abspath(script_path)}" --minimized'


def get_autostart(winreg_mod=None):
    wr = winreg_mod or winreg
    try:
        with wr.OpenKey(wr.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, wr.KEY_READ) as key:
            val, _ = wr.QueryValueEx(key, AUTOSTART_VALUE_NAME)
            return bool(val)
    except FileNotFoundError:
        return False
    except Exception as e:
        logger.debug("get_autostart error: %s", e)
        return False


def set_autostart(enable, script_path, winreg_mod=None):
    wr = winreg_mod or winreg
    try:
        with wr.OpenKey(wr.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, wr.KEY_SET_VALUE) as key:
            if enable:
                wr.SetValueEx(key, AUTOSTART_VALUE_NAME, 0, wr.REG_SZ, build_autostart_command(script_path))
                for legacy_name in ("Power Timer", "PowerTimer"):
                    try:
                        wr.DeleteValue(key, legacy_name)
                    except FileNotFoundError:
                        pass
            else:
                for val_name in (AUTOSTART_VALUE_NAME, "Power Timer", "PowerTimer"):
                    try:
                        wr.DeleteValue(key, val_name)
                    except FileNotFoundError:
                        pass
        logger.info("Autostart set to %s", bool(enable))
        return {"status": "success", "enabled": bool(enable)}
    except Exception as e:
        logger.error("set_autostart error: %s", e)
        return {"status": "error", "message": f"Gagal mengatur autostart: {e}"}


class AudioFadeController:
    """COM-safe master volume fade-out with automatic restore on cancel or resume."""

    def __init__(self, endpoint_factory=None):
        self._endpoint_factory = endpoint_factory
        self._com_initialized = False
        self.fade_started = False
        self.fade_start_time = None
        self.fade_actual_duration = 300.0
        self.initial_volume = None

    def init_com(self):
        if self._com_initialized:
            return
        if _ensure_pycaw() and _comtypes_mod is not None:
            try:
                _comtypes_mod.CoInitialize()
                self._com_initialized = True
            except Exception as e:
                logger.warning("CoInitialize failed in timer thread: %s", e)

    def uninit_com(self):
        if self._com_initialized and _comtypes_mod is not None:
            try:
                _comtypes_mod.CoUninitialize()
            except Exception:
                pass
            self._com_initialized = False

    def _get_volume_endpoint(self):
        if self._endpoint_factory is not None:
            return self._endpoint_factory()
        if not _ensure_pycaw():
            return None
        if not self._com_initialized:
            self.init_com()
        try:
            devices = _AudioUtilities.GetSpeakers()
            interface = devices.Activate(_IAudioEndpointVolume._iid_, _CLSCTX_ALL, None)
            return ctypes.cast(interface, POINTER(_IAudioEndpointVolume))
        except Exception as e:
            logger.debug("Audio endpoint error: %s", e)
            return None

    def step(self, now, diff, fade_duration_secs=300.0):
        if self._endpoint_factory is None and not _ensure_pycaw():
            return
        if diff <= fade_duration_secs and not self.fade_started:
            vol = self._get_volume_endpoint()
            if vol is not None:
                try:
                    self.initial_volume = vol.GetMasterVolumeLevelScalar()
                    self.fade_started = True
                    self.fade_start_time = now
                    self.fade_actual_duration = min(fade_duration_secs, max(diff, 1.0))
                except Exception as e:
                    logger.warning("Audio fade init failed: %s", e)

        if self.fade_started and self.fade_start_time and self.initial_volume is not None:
            elapsed = (now - self.fade_start_time).total_seconds()
            ratio = max(0.0, 1.0 - (elapsed / self.fade_actual_duration))
            vol = self._get_volume_endpoint()
            if vol is not None:
                try:
                    vol.SetMasterVolumeLevelScalar(self.initial_volume * ratio, None)
                except Exception as e:
                    logger.debug("Audio fade step failed: %s", e)

    def restore(self, retry_on_resume=False):
        saved_vol = self.initial_volume
        was_started = self.fade_started
        self.fade_started = False
        self.fade_start_time = None
        self.initial_volume = None

        if not was_started or saved_vol is None:
            return

        restored = False
        vol = self._get_volume_endpoint()
        if vol is not None:
            try:
                vol.SetMasterVolumeLevelScalar(float(saved_vol), None)
                restored = True
            except Exception as e:
                logger.warning("Failed restoring audio volume: %s", e)

        if not restored and retry_on_resume:
            def _retry():
                time.sleep(1.5)
                if self._endpoint_factory is not None:
                    v = self._endpoint_factory()
                    if v is not None:
                        try:
                            v.SetMasterVolumeLevelScalar(float(saved_vol), None)
                        except Exception:
                            pass
                    return
                if not _ensure_pycaw() or _comtypes_mod is None:
                    return
                try:
                    _comtypes_mod.CoInitialize()
                    devices = _AudioUtilities.GetSpeakers()
                    interface = devices.Activate(_IAudioEndpointVolume._iid_, _CLSCTX_ALL, None)
                    v = ctypes.cast(interface, POINTER(_IAudioEndpointVolume))
                    v.SetMasterVolumeLevelScalar(float(saved_vol), None)
                except Exception as e:
                    logger.warning("Retry restoring audio volume failed: %s", e)
                finally:
                    try:
                        _comtypes_mod.CoUninitialize()
                    except Exception:
                        pass

            threading.Thread(target=_retry, daemon=True).start()
