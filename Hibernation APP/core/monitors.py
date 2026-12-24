"""System sensors: Windows PDH GPU monitor, CPU, Network, Battery, and Process watcher."""

import ctypes
from ctypes import wintypes
import subprocess
import threading
import time
import psutil

from core.config import IGNORED_SYSTEM_PROCS, logger

PDH_FMT_DOUBLE = 0x00000200


class _PDH_FMT_COUNTERVALUE(ctypes.Structure):
    class _VALUE(ctypes.Union):
        _fields_ = [
            ("longValue", ctypes.c_long),
            ("doubleValue", ctypes.c_double),
            ("strValue", wintypes.LPCWSTR),
            ("data", ctypes.c_byte * 8),
        ]

    _fields_ = [("CStatus", wintypes.DWORD), ("data", _VALUE)]


class _PDH_FMT_COUNTERVALUE_ITEM_W(ctypes.Structure):
    _fields_ = [("szName", wintypes.LPWSTR), ("FmtValue", _PDH_FMT_COUNTERVALUE)]


class WindowsPDHGPUMonitor:
    """Reads GPU Engine utilization matching Windows Task Manager via pdh.dll."""

    def __init__(self):
        self.pdh = getattr(ctypes, "windll", None) and getattr(ctypes.windll, "pdh", None)
        self.hQuery = wintypes.HANDLE()
        self.hCounter = wintypes.HANDLE()
        self.initialized = False
        self.last_collect = 0.0
        self.cached_val = 0.0
        self._consecutive_errors = 0
        self._lock = threading.RLock()
        if self.pdh:
            self._init_pdh()

    def _init_pdh(self):
        try:
            self.hQuery = wintypes.HANDLE()
            self.hCounter = wintypes.HANDLE()
            res = self.pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.hQuery))
            if res != 0:
                return
            res = self.pdh.PdhAddEnglishCounterW(
                self.hQuery,
                r"\GPU Engine(*)\Utilization Percentage",
                0,
                ctypes.byref(self.hCounter),
            )
            if res != 0:
                self.pdh.PdhCloseQuery(self.hQuery)
                self.hQuery = wintypes.HANDLE()
                return
            self.pdh.PdhCollectQueryData(self.hQuery)
            time.sleep(0.05)
            self.last_collect = 0.0
            self._consecutive_errors = 0
            self.initialized = True
        except Exception as e:
            logger.warning("PDH GPU init failed: %s", e)
            self.initialized = False

    def _record_error(self):
        self._consecutive_errors += 1
        if self._consecutive_errors >= 3:
            logger.warning("PDH GPU query failed 3x, re-initializing")
            self.close()
            self._init_pdh()

    def get_load(self):
        with self._lock:
            return self._get_load_unlocked()

    def _get_load_unlocked(self):
        if not self.initialized:
            return None
        now = time.monotonic()
        if now - self.last_collect < 0.5:
            return self.cached_val

        self.last_collect = now
        res = self.pdh.PdhCollectQueryData(self.hQuery)
        if res != 0:
            self._record_error()
            return self.cached_val

        buf_size = wintypes.DWORD(0)
        item_count = wintypes.DWORD(0)
        self.pdh.PdhGetFormattedCounterArrayW(
            self.hCounter, PDH_FMT_DOUBLE, ctypes.byref(buf_size), ctypes.byref(item_count), None
        )
        if buf_size.value == 0:
            self._consecutive_errors = 0
            self.cached_val = 0.0
            return 0.0

        buf = (ctypes.c_byte * buf_size.value)()
        res = self.pdh.PdhGetFormattedCounterArrayW(
            self.hCounter,
            PDH_FMT_DOUBLE,
            ctypes.byref(buf_size),
            ctypes.byref(item_count),
            ctypes.cast(buf, ctypes.c_void_p),
        )
        if res != 0:
            self._record_error()
            return self.cached_val

        self._consecutive_errors = 0
        items = ctypes.cast(buf, ctypes.POINTER(_PDH_FMT_COUNTERVALUE_ITEM_W))

        adapter_engines = {}
        for i in range(item_count.value):
            item = items[i]
            if item.FmtValue.CStatus != 0:
                continue
            val = item.FmtValue.data.doubleValue
            if val < 0.05:
                continue
            name = item.szName
            if not name:
                continue
            parts = name.split("_")
            try:
                l_idx = parts.index("luid") + 1
                luid = parts[l_idx] + "_" + parts[l_idx + 1]
                phys_idx = parts.index("phys") + 1
                eng_idx = parts.index("eng") + 1
                eng_type_idx = parts.index("engtype") + 1
                eng_key = parts[phys_idx] + "_" + parts[eng_idx] + "_" + parts[eng_type_idx]

                adapter_engines.setdefault(luid, {}).setdefault(eng_key, 0.0)
                adapter_engines[luid][eng_key] += val
            except Exception:
                continue

        if not adapter_engines:
            self.cached_val = 0.0
            return 0.0

        max_gpu_load = 0.0
        for engines in adapter_engines.values():
            if engines:
                adapter_val = min(100.0, max(engines.values()))
                if adapter_val > max_gpu_load:
                    max_gpu_load = adapter_val

        self.cached_val = round(max_gpu_load, 1)
        return self.cached_val

    def close(self):
        with self._lock:
            if self.initialized and self.hQuery and self.pdh:
                try:
                    self.pdh.PdhCloseQuery(self.hQuery)
                except Exception:
                    pass
                self.hQuery = wintypes.HANDLE()
                self.hCounter = wintypes.HANDLE()
                self.initialized = False


_gpu_lock = threading.Lock()
_gpu_pdh_monitor = None
_gpu_load_cache = 0.0
_gpu_last_read = 0.0
_has_nvidia_smi = None
_has_cim_gpu = None
_preview_net_io = None
_preview_net_time = 0.0


def _read_gpu_load_nvidia():
    global _has_nvidia_smi
    if _has_nvidia_smi is False:
        return None
    try:
        res = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=1.5,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if res.returncode == 0 and res.stdout.strip():
            _has_nvidia_smi = True
            vals = [float(l.strip()) for l in res.stdout.strip().splitlines() if l.strip().isdigit()]
            if vals:
                return max(vals)
    except Exception:
        _has_nvidia_smi = False
    return None


def _read_gpu_load_wmi():
    global _has_cim_gpu
    if _has_cim_gpu is False:
        return None
    try:
        ps_cmd = (
            "(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine "
            "| Measure-Object -Property UtilizationPercentage -Maximum).Maximum"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=2.0,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        out = result.stdout.strip()
        if result.returncode == 0 and out:
            _has_cim_gpu = True
            return min(100.0, max(0.0, float(out)))
    except Exception:
        _has_cim_gpu = False
    return None


def get_gpu_load():
    """Return GPU load% (0-100) synchronized with Windows Task Manager (thread-safe)."""
    global _gpu_pdh_monitor, _gpu_load_cache, _gpu_last_read
    with _gpu_lock:
        now = time.monotonic()
        if now - _gpu_last_read < 0.5:
            return _gpu_load_cache

        if _gpu_pdh_monitor is None:
            try:
                _gpu_pdh_monitor = WindowsPDHGPUMonitor()
            except Exception:
                _gpu_pdh_monitor = False

        val = None
        if _gpu_pdh_monitor and _gpu_pdh_monitor.initialized:
            val = _gpu_pdh_monitor.get_load()
        if val is None:
            val = _read_gpu_load_nvidia()
        if val is None:
            val = _read_gpu_load_wmi()

        if val is not None:
            _gpu_load_cache = val
            _gpu_last_read = now
            return val
        return _gpu_load_cache


def close_gpu_monitor():
    global _gpu_pdh_monitor
    with _gpu_lock:
        if _gpu_pdh_monitor and hasattr(_gpu_pdh_monitor, "close"):
            try:
                _gpu_pdh_monitor.close()
            except Exception:
                pass
        _gpu_pdh_monitor = None


def find_matching_processes(target_spec, psutil_mod=None):
    pm = psutil_mod or psutil
    if not target_spec:
        return 0
    tokens = [t.strip().lower() for t in str(target_spec).split(",") if t.strip()]
    if not tokens:
        return 0
    matched = 0
    for proc in pm.process_iter(["name"]):
        try:
            pname = (proc.info.get("name") or "").lower()
            if not pname:
                continue
            for tok in tokens:
                if pname == tok or pname == f"{tok}.exe" or tok in pname:
                    matched += 1
                    break
        except (pm.NoSuchProcess, pm.AccessDenied, pm.ZombieProcess):
            continue
    return matched


def get_running_processes(psutil_mod=None):
    """Return top notable running user processes sorted by memory usage."""
    pm = psutil_mod or psutil
    seen = {}
    for proc in pm.process_iter(["name", "memory_info"]):
        try:
            name = proc.info.get("name")
            if not name:
                continue
            low = name.lower()
            if low in IGNORED_SYSTEM_PROCS:
                continue
            mem = proc.info.get("memory_info")
            rss = mem.rss if mem else 0
            if low not in seen or rss > seen[low][1]:
                seen[low] = (name, rss)
        except (pm.NoSuchProcess, pm.AccessDenied, pm.ZombieProcess):
            continue
    ordered = sorted(seen.values(), key=lambda x: x[1], reverse=True)
    return [name for name, _ in ordered[:40]]


def get_live_sensor(sensor_type="network", extra="", gpu_fn=None, proc_fn=None, psutil_mod=None):
    """Lightweight live sensor reading for Smart Trigger UI preview."""
    global _preview_net_io, _preview_net_time
    pm = psutil_mod or psutil
    read_gpu = gpu_fn or get_gpu_load
    find_proc = proc_fn or (lambda s: find_matching_processes(s, pm))
    try:
        if sensor_type == "cpu":
            return {"value": round(pm.cpu_percent(interval=None), 1), "unit": "%", "available": True}
        if sensor_type == "gpu":
            gpu = read_gpu()
            if gpu is None:
                return {"value": None, "unit": "%", "available": False}
            return {"value": round(gpu, 1), "unit": "%", "available": True}
        if sensor_type == "network":
            now = time.monotonic()
            cur = pm.net_io_counters()
            if _preview_net_io is None or (now - _preview_net_time) > 10.0:
                _preview_net_io = cur
                _preview_net_time = now
                return {"value": 0.0, "unit": "KB/s", "available": True}
            dt = max(0.1, now - _preview_net_time)
            delta = max(0, cur.bytes_recv - _preview_net_io.bytes_recv) + max(
                0, cur.bytes_sent - _preview_net_io.bytes_sent
            )
            _preview_net_io = cur
            _preview_net_time = now
            return {"value": round((delta / 1024.0) / dt, 1), "unit": "KB/s", "available": True}
        if sensor_type == "battery":
            bat = pm.sensors_battery()
            if bat is None:
                return {"value": None, "unit": "%", "available": False}
            return {
                "value": round(float(bat.percent), 1),
                "unit": "%",
                "plugged": bool(bat.power_plugged),
                "available": True,
            }
        if sensor_type == "process":
            if not extra or not str(extra).strip():
                return {"value": None, "unit": "", "running": False, "available": False}
            cnt = find_proc(extra)
            return {"value": cnt, "unit": "aktif", "running": cnt > 0, "available": True}
        if sensor_type == "combined":
            cpu_v = round(pm.cpu_percent(interval=None), 1)
            gpu_raw = read_gpu()
            gpu_v = round(gpu_raw, 1) if gpu_raw is not None else None
            net_d = get_live_sensor("network", gpu_fn=read_gpu, proc_fn=find_proc, psutil_mod=pm)
            net_v = net_d.get("value", 0.0) if net_d.get("available") else 0.0
            return {"value": cpu_v, "cpu": cpu_v, "gpu": gpu_v, "network": net_v, "unit": "", "available": True}
    except Exception as e:
        logger.debug("get_live_sensor(%s) error: %s", sensor_type, e)
    return {"value": None, "unit": "", "available": False}


def get_system_caps(gpu_fn=None, hibernate_allowed_fn=None, psutil_mod=None):
    """Returns system capabilities: GPU, battery, and hibernate availability."""
    pm = psutil_mod or psutil
    read_gpu = gpu_fn or get_gpu_load
    gpu_load = read_gpu()
    battery = pm.sensors_battery()
    hib_ok = bool(hibernate_allowed_fn()) if hibernate_allowed_fn else True
    return {
        "gpu_available": gpu_load is not None,
        "battery_available": battery is not None,
        "hibernate_allowed": hib_ok,
        "current_gpu": round(gpu_load, 1) if gpu_load is not None else None,
        "current_cpu": round(pm.cpu_percent(interval=None), 1),
    }
