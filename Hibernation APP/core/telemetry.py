"""Single-producer telemetry collector with NIC filtering, rolling averages, and lazy idle mode."""

from collections import deque
from dataclasses import dataclass
import threading
import time
import psutil

from core.config import IGNORED_SYSTEM_PROCS, logger
from core import monitors as _monitors

ALL_PHYSICAL_INTERFACE = "all_physical"

VIRTUAL_NIC_KEYWORDS = (
    "loopback",
    "vethernet",
    "wsl",
    "hyper-v",
    "bluetooth",
    "teredo",
    "isatap",
    "wintun",
    "wireguard",
    "tap",
    "zerotier",
    "tailscale",
    "vpn",
    "vmware",
    "virtualbox",
    "vbox",
    "npcap",
    "miniport",
    "pseudo",
    "6to4",
)


def is_physical_interface(name):
    low = str(name or "").lower()
    if not low:
        return False
    return not any(kw in low for kw in VIRTUAL_NIC_KEYWORDS)


def list_network_interfaces(psutil_mod=None):
    pm = psutil_mod or psutil
    result = [
        {
            "id": ALL_PHYSICAL_INTERFACE,
            "label": "All Physical Adapters",
            "is_up": True,
            "physical": True,
        }
    ]
    try:
        pernic = pm.net_io_counters(pernic=True) or {}
        stats = pm.net_if_stats() if hasattr(pm, "net_if_stats") else {}
        for name in sorted(pernic.keys()):
            st = stats.get(name)
            is_up = bool(st.isup) if st is not None else True
            result.append(
                {
                    "id": name,
                    "label": name,
                    "is_up": is_up,
                    "physical": is_physical_interface(name),
                }
            )
    except Exception as e:
        logger.debug("list_network_interfaces failed: %s", e)
    return result


def find_matching_processes(target_spec, psutil_mod=None):
    """Exact executable name match (comma-separated, optional .exe suffix)."""
    pm = psutil_mod or psutil
    if not target_spec:
        return 0
    tokens = set()
    for raw in str(target_spec).split(","):
        tok = raw.strip().lower()
        if not tok:
            continue
        tokens.add(tok)
        if not tok.endswith(".exe"):
            tokens.add(f"{tok}.exe")
    if not tokens:
        return 0

    matched = 0
    for proc in pm.process_iter(["name"]):
        try:
            pname = (proc.info.get("name") or "").strip().lower()
            if pname and pname in tokens:
                matched += 1
        except (pm.NoSuchProcess, pm.AccessDenied, pm.ZombieProcess):
            continue
    return matched


def get_running_processes(psutil_mod=None):
    """On-demand list of top running user processes sorted by memory usage."""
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


@dataclass(frozen=True)
class TelemetrySnapshot:
    timestamp: float = 0.0
    warmed_up: bool = False
    cpu_raw: float = 0.0
    cpu_avg: float = 0.0
    gpu_raw: float | None = None
    gpu_avg: float | None = None
    gpu_available: bool = False
    net_raw_kbps: float = 0.0
    net_avg_kbps: float = 0.0
    net_interface: str = ALL_PHYSICAL_INTERFACE
    interface_available: bool = True
    battery_percent: float | None = None
    battery_plugged: bool | None = None
    battery_available: bool = False
    process_spec: str = ""
    process_count: int = 0
    process_checked_at: float = 0.0


class TelemetryCollector:
    """Thread-safe single-producer telemetry collector with warmup, rolling averages, and lazy idle."""

    def __init__(
        self,
        psutil_fn=None,
        gpu_fn=None,
        proc_fn=None,
        monotonic_fn=None,
        net_window=10,
        cpu_window=3,
        gpu_window=3,
        proc_scan_interval=2.5,
    ):
        self._psutil_fn = psutil_fn or (lambda: psutil)
        self._gpu_fn = gpu_fn or _monitors.get_gpu_load
        self._proc_fn = proc_fn
        self._monotonic_fn = monotonic_fn or time.monotonic

        self._lock = threading.RLock()
        self._cpu_history = deque(maxlen=max(1, int(cpu_window)))
        self._gpu_history = deque(maxlen=max(1, int(gpu_window)))
        self._net_history = deque(maxlen=max(1, int(net_window)))
        self._proc_scan_interval = float(proc_scan_interval)

        self._net_interface = ALL_PHYSICAL_INTERFACE
        self._prev_net_counters = None
        self._prev_sample_time = None
        self._baseline_ready = False
        self._monitoring_active = False
        self._ui_preview_until = 0.0
        self._ui_preview_ttl = 5.0

        self._last_proc_spec = ""
        self._last_proc_count = 0
        self._last_proc_scan = 0.0

        self._snapshot = TelemetrySnapshot()

    @property
    def monitoring_active(self):
        with self._lock:
            return self._monitoring_active

    @property
    def is_idle(self):
        with self._lock:
            return not self._monitoring_active

    @property
    def is_paused(self):
        with self._lock:
            return (not self._monitoring_active) and (self._monotonic_fn() > self._ui_preview_until)

    def set_monitoring_active(self, active):
        with self._lock:
            self._monitoring_active = bool(active)

    def set_network_interface(self, interface_name):
        clean = str(interface_name or "").strip() or ALL_PHYSICAL_INTERFACE
        with self._lock:
            if clean != self._net_interface:
                self._net_interface = clean
                self._net_history.clear()
                self._prev_net_counters = None
                self._baseline_ready = False

    def get_network_interface(self):
        with self._lock:
            return self._net_interface

    def reset_buffers(self, warmup_now=False):
        """Clear rolling averages & baseline counters (e.g. on tick gap >10s or snooze expiry)."""
        with self._lock:
            self._cpu_history.clear()
            self._gpu_history.clear()
            self._net_history.clear()
            self._prev_net_counters = None
            self._prev_sample_time = None
            self._baseline_ready = False
            self._last_proc_scan = 0.0
            self._snapshot = TelemetrySnapshot(
                timestamp=self._monotonic_fn(),
                warmed_up=False,
                net_interface=self._net_interface,
            )
            if warmup_now:
                self._warmup_unlocked()

    def _read_pernic(self, pm):
        try:
            data = pm.net_io_counters(pernic=True)
            if isinstance(data, dict):
                return data
        except TypeError:
            # Fallback if a mock only implements net_io_counters() without pernic
            total = pm.net_io_counters()
            if total is not None:
                return {"Ethernet": total}
        except Exception as e:
            logger.debug("net_io_counters(pernic=True) error: %s", e)
        return {}

    def _warmup_unlocked(self):
        pm = self._psutil_fn()
        now = self._monotonic_fn()
        try:
            pm.cpu_percent(interval=None)
        except Exception:
            pass
        pernic = self._read_pernic(pm)
        self._prev_net_counters = {
            k: (int(v.bytes_recv), int(v.bytes_sent)) for k, v in pernic.items()
        }
        self._prev_sample_time = now
        self._baseline_ready = True

    def _compute_network_sample(self, pernic, dt):
        """Compute KB/s for active NIC filter; guard negative deltas and missing NIC."""
        target = self._net_interface
        curr_map = {k: (int(v.bytes_recv), int(v.bytes_sent)) for k, v in pernic.items()}

        if target != ALL_PHYSICAL_INTERFACE:
            if target not in curr_map:
                if self._prev_net_counters is not None:
                    self._prev_net_counters.pop(target, None)
                return False, 0.0, False  # interface_available=False, skip history push
            prev = self._prev_net_counters.get(target) if self._prev_net_counters else None
            curr_r, curr_s = curr_map[target]
            if self._prev_net_counters is None:
                self._prev_net_counters = {}
            self._prev_net_counters[target] = (curr_r, curr_s)
            if prev is None:
                return True, 0.0, False  # newly appeared NIC -> baseline only
            prev_r, prev_s = prev
            if curr_r < prev_r or curr_s < prev_s:
                return True, 0.0, False  # negative delta (adapter reset/reconnect) -> skip tick
            delta = (curr_r - prev_r) + (curr_s - prev_s)
            return True, (delta / 1024.0) / max(dt, 0.1), True

        # Default: ALL_PHYSICAL_INTERFACE (exclude virtual/tunnel adapters)
        phys_names = [k for k in curr_map.keys() if is_physical_interface(k)]
        if not phys_names:
            self._prev_net_counters = curr_map
            return False, 0.0, False

        prev_map = self._prev_net_counters or {}
        total_delta = 0
        had_negative = False
        compared = 0
        for name in phys_names:
            curr_r, curr_s = curr_map[name]
            if name in prev_map:
                prev_r, prev_s = prev_map[name]
                if curr_r < prev_r or curr_s < prev_s:
                    had_negative = True
                else:
                    total_delta += (curr_r - prev_r) + (curr_s - prev_s)
                    compared += 1

        self._prev_net_counters = curr_map
        if had_negative or compared == 0:
            return True, 0.0, False
        return True, (total_delta / 1024.0) / max(dt, 0.1), True

    def sample_once(self, dt=None, process_spec="", read_gpu=True):
        """Produce one telemetry snapshot (single producer). Discards first warmup tick."""
        with self._lock:
            pm = self._psutil_fn()
            now = self._monotonic_fn()

            if not self._baseline_ready:
                self._warmup_unlocked()
                bat = None
                try:
                    bat = pm.sensors_battery()
                except Exception:
                    pass
                self._snapshot = TelemetrySnapshot(
                    timestamp=now,
                    warmed_up=False,
                    net_interface=self._net_interface,
                    interface_available=(
                        self._net_interface == ALL_PHYSICAL_INTERFACE
                        or self._net_interface in (self._prev_net_counters or {})
                    ),
                    battery_percent=round(float(bat.percent), 1) if bat is not None else None,
                    battery_plugged=bool(bat.power_plugged) if bat is not None else None,
                    battery_available=bat is not None,
                )
                return self._snapshot

            elapsed = dt if dt is not None else (
                (now - self._prev_sample_time) if self._prev_sample_time is not None else 1.0
            )
            elapsed = max(0.05, float(elapsed))
            self._prev_sample_time = now

            # CPU (3-sample rolling average)
            try:
                cpu_raw = float(pm.cpu_percent(interval=None))
            except Exception:
                cpu_raw = 0.0
            self._cpu_history.append(cpu_raw)
            cpu_avg = sum(self._cpu_history) / len(self._cpu_history)

            # GPU (thread-safe PDH/fallback, 3-sample rolling average)
            gpu_raw = None
            gpu_avg = self._snapshot.gpu_avg
            gpu_avail = self._snapshot.gpu_available
            if read_gpu:
                try:
                    gpu_raw = self._gpu_fn()
                except Exception:
                    gpu_raw = None
                if gpu_raw is not None:
                    self._gpu_history.append(float(gpu_raw))
                    gpu_avg = sum(self._gpu_history) / len(self._gpu_history)
                    gpu_avail = True
                elif not self._gpu_history:
                    gpu_avg = None
                    gpu_avail = False

            # Network (NIC filtered, anti-negative-delta, 10s rolling average)
            pernic = self._read_pernic(pm)
            iface_ok, net_raw, push_net = self._compute_network_sample(pernic, elapsed)
            if push_net:
                self._net_history.append(net_raw)
            if not iface_ok:
                net_avg = 0.0
            elif self._net_history:
                net_avg = sum(self._net_history) / len(self._net_history)
            else:
                net_avg = net_raw

            # Battery
            bat = None
            try:
                bat = pm.sensors_battery()
            except Exception:
                bat = None
            bat_pct = round(float(bat.percent), 1) if bat is not None else None
            bat_plug = bool(bat.power_plugged) if bat is not None else None

            # Process watcher (rate-limited, zero scanning when process_spec is empty)
            clean_spec = str(process_spec or "").strip()
            proc_cnt = 0
            proc_checked_at = self._last_proc_scan
            if clean_spec:
                spec_changed = clean_spec != self._last_proc_spec
                if spec_changed or (now - self._last_proc_scan) >= self._proc_scan_interval:
                    fn = self._proc_fn or (lambda s: find_matching_processes(s, psutil_mod=pm))
                    try:
                        proc_cnt = int(fn(clean_spec))
                    except Exception:
                        proc_cnt = 0
                    self._last_proc_spec = clean_spec
                    self._last_proc_count = proc_cnt
                    self._last_proc_scan = now
                    proc_checked_at = now
                else:
                    proc_cnt = self._last_proc_count
            else:
                self._last_proc_spec = ""
                self._last_proc_count = 0

            self._snapshot = TelemetrySnapshot(
                timestamp=now,
                warmed_up=True,
                cpu_raw=round(cpu_raw, 1),
                cpu_avg=round(cpu_avg, 1),
                gpu_raw=round(float(gpu_raw), 1) if gpu_raw is not None else None,
                gpu_avg=round(float(gpu_avg), 1) if gpu_avg is not None else None,
                gpu_available=gpu_avail,
                net_raw_kbps=round(net_raw, 1),
                net_avg_kbps=round(net_avg, 1),
                net_interface=self._net_interface,
                interface_available=iface_ok,
                battery_percent=bat_pct,
                battery_plugged=bat_plug,
                battery_available=bat is not None,
                process_spec=clean_spec,
                process_count=proc_cnt,
                process_checked_at=proc_checked_at,
            )
            return self._snapshot

    def get_snapshot(self, allow_lazy_sample=False, process_spec="", min_age=0.9):
        """Return cached snapshot. Never samples while MONITORING is active; auto-pauses >5s after UI stops."""
        with self._lock:
            now = self._monotonic_fn()
            if allow_lazy_sample and not self._monitoring_active:
                was_paused = now > self._ui_preview_until
                self._ui_preview_until = now + self._ui_preview_ttl
                if was_paused and self._prev_sample_time is not None and (now - self._prev_sample_time) > self._ui_preview_ttl:
                    self._baseline_ready = False
                stale = (now - self._snapshot.timestamp) >= min_age or not self._snapshot.warmed_up
                spec_changed = bool(process_spec) and process_spec.strip() != self._last_proc_spec
                if stale or spec_changed:
                    return self.sample_once(process_spec=process_spec)
            return self._snapshot

    def get_live_sensor_view(self, sensor_type="network", extra=""):
        """Read-only view for UI Smart Trigger preview (uses cache during MONITORING, lazy-samples when IDLE)."""
        proc_spec = extra.strip() if sensor_type == "process" else ""
        snap = self.get_snapshot(allow_lazy_sample=True, process_spec=proc_spec)
        if sensor_type == "cpu":
            return {"value": snap.cpu_avg, "unit": "%", "available": True}
        if sensor_type == "gpu":
            if not snap.gpu_available or snap.gpu_avg is None:
                return {"value": None, "unit": "%", "available": False}
            return {"value": snap.gpu_avg, "unit": "%", "available": True}
        if sensor_type == "network":
            return {
                "value": snap.net_avg_kbps if snap.interface_available else None,
                "unit": "KB/s",
                "interface": snap.net_interface,
                "interface_available": snap.interface_available,
                "available": snap.interface_available,
            }
        if sensor_type == "battery":
            if not snap.battery_available:
                return {"value": None, "unit": "%", "available": False}
            return {
                "value": snap.battery_percent,
                "unit": "%",
                "plugged": bool(snap.battery_plugged),
                "available": True,
            }
        if sensor_type == "process":
            if not proc_spec:
                return {"value": None, "unit": "", "running": False, "available": False}
            return {
                "value": snap.process_count,
                "unit": "active",
                "running": snap.process_count > 0,
                "available": True,
            }
        if sensor_type == "combined":
            return {
                "value": snap.cpu_avg,
                "cpu": snap.cpu_avg,
                "gpu": snap.gpu_avg if snap.gpu_available else None,
                "network": snap.net_avg_kbps if snap.interface_available else None,
                "interface_available": snap.interface_available,
                "unit": "",
                "available": True,
            }
        return {"value": None, "unit": "", "available": False}
