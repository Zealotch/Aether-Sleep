import os
import sys
import subprocess
import json
import eel
import time
import threading
from datetime import datetime, timedelta
import ctypes
from ctypes import wintypes
from PIL import Image
import pystray
from winotify import Notification, audio
import activity_history
import psutil
import urllib.request
import urllib.error

# --- GPU Monitoring (via Windows PDH Performance Counters with nvidia-smi / WMI fallback) ---
class WindowsPDHGPUMonitor:
    """Accurately reads GPU Engine utilization matching Windows Task Manager via pdh.dll."""
    def __init__(self):
        self.pdh = getattr(ctypes, "windll", None) and getattr(ctypes.windll, "pdh", None)
        self.hQuery = wintypes.HANDLE()
        self.hCounter = wintypes.HANDLE()
        self.initialized = False
        self.last_collect = 0.0
        self.cached_val = 0.0
        if self.pdh:
            self._init_pdh()

    def _init_pdh(self):
        try:
            res = self.pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.hQuery))
            if res != 0:
                return
            res = self.pdh.PdhAddEnglishCounterW(self.hQuery, r"\GPU Engine(*)\Utilization Percentage", 0, ctypes.byref(self.hCounter))
            if res != 0:
                self.pdh.PdhCloseQuery(self.hQuery)
                return
            self.pdh.PdhCollectQueryData(self.hQuery)
            time.sleep(0.05)
            self.last_collect = 0.0
            self.initialized = True
        except Exception:
            self.initialized = False

    def get_load(self):
        if not self.initialized:
            return None
        now = time.monotonic()
        if now - self.last_collect < 0.5:
            return self.cached_val

        self.last_collect = now
        res = self.pdh.PdhCollectQueryData(self.hQuery)
        if res != 0:
            return self.cached_val

        PDH_FMT_DOUBLE = 0x00000200
        buf_size = wintypes.DWORD(0)
        item_count = wintypes.DWORD(0)
        self.pdh.PdhGetFormattedCounterArrayW(self.hCounter, PDH_FMT_DOUBLE, ctypes.byref(buf_size), ctypes.byref(item_count), None)
        if buf_size.value == 0:
            self.cached_val = 0.0
            return 0.0

        buf = (ctypes.c_byte * buf_size.value)()
        res = self.pdh.PdhGetFormattedCounterArrayW(self.hCounter, PDH_FMT_DOUBLE, ctypes.byref(buf_size), ctypes.byref(item_count), ctypes.cast(buf, ctypes.c_void_p))
        if res != 0:
            return self.cached_val

        class _PDH_FMT_COUNTERVALUE(ctypes.Structure):
            class _VALUE(ctypes.Union):
                _fields_ = [
                    ('longValue', ctypes.c_long),
                    ('doubleValue', ctypes.c_double),
                    ('strValue', wintypes.LPCWSTR),
                    ('data', ctypes.c_byte * 8)
                ]
            _fields_ = [('CStatus', wintypes.DWORD), ('data', _VALUE)]

        class _PDH_FMT_COUNTERVALUE_ITEM_W(ctypes.Structure):
            _fields_ = [('szName', wintypes.LPWSTR), ('FmtValue', _PDH_FMT_COUNTERVALUE)]

        items = ctypes.cast(buf, ctypes.POINTER(_PDH_FMT_COUNTERVALUE_ITEM_W))

        # Windows Task Manager GPU calculation:
        # 1. Sum engine utilization across processes for each physical engine instance on each adapter.
        # 2. Adapter utilization = max utilization of any engine on that adapter (busiest engine).
        # 3. Overall GPU utilization = max utilization across all GPU adapters.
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
            parts = name.split('_')
            try:
                l_idx = parts.index('luid') + 1
                luid = parts[l_idx] + '_' + parts[l_idx + 1]
                phys_idx = parts.index('phys') + 1
                eng_idx = parts.index('eng') + 1
                eng_type_idx = parts.index('engtype') + 1
                eng_key = parts[phys_idx] + '_' + parts[eng_idx] + '_' + parts[eng_type_idx]
                
                adapter_engines.setdefault(luid, {}).setdefault(eng_key, 0.0)
                adapter_engines[luid][eng_key] += val
            except Exception:
                continue

        if not adapter_engines:
            self.cached_val = 0.0
            return 0.0

        max_gpu_load = 0.0
        for luid, engines in adapter_engines.items():
            if engines:
                busiest_engine_val = max(engines.values())
                adapter_val = min(100.0, busiest_engine_val)
                if adapter_val > max_gpu_load:
                    max_gpu_load = adapter_val

        self.cached_val = round(max_gpu_load, 1)
        return self.cached_val

    def close(self):
        if self.initialized and self.hQuery and self.pdh:
            try:
                self.pdh.PdhCloseQuery(self.hQuery)
            except Exception:
                pass
            self.initialized = False

_gpu_pdh_monitor = None
_gpu_load_cache = 0.0
_gpu_last_read = 0.0
_has_nvidia_smi = None

def _read_gpu_load_nvidia():
    """Read GPU load% from nvidia-smi (fast, ~0.08s)."""
    global _has_nvidia_smi
    if _has_nvidia_smi is False:
        return None
    try:
        res = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=1.5,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        if res.returncode == 0 and res.stdout.strip():
            _has_nvidia_smi = True
            lines = res.stdout.strip().splitlines()
            vals = [float(l.strip()) for l in lines if l.strip().isdigit()]
            if vals:
                return max(vals)
    except Exception:
        _has_nvidia_smi = False
    return None

def _read_gpu_load_wmi():
    """Read GPU load% from WMI fallback. Returns float 0-100 or None on failure."""
    try:
        result = subprocess.run(
            ["wmic", "path", "Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine",
             "get", "UtilizationPercentage", "/format:csv"],
            capture_output=True, text=True, timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        vals = []
        for line in result.stdout.strip().splitlines():
            parts = line.strip().split(',')
            if len(parts) >= 2:
                try:
                    v = float(parts[-1])
                    vals.append(v)
                except ValueError:
                    pass
        if vals:
            return max(vals)
    except Exception:
        pass
    return None

def get_gpu_load():
    """Return GPU load% (0-100) synchronized with Windows Task Manager."""
    global _gpu_pdh_monitor, _gpu_load_cache, _gpu_last_read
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

def send_discord_message(webhook_url, message):
    if not webhook_url or not webhook_url.startswith("http"):
        return
    try:
        data = json.dumps({"content": message}).encode("utf-8")
        req = urllib.request.Request(webhook_url, data=data, headers={
            "Content-Type": "application/json",
            "User-Agent": "AetherSleep/3.0"
        })
        urllib.request.urlopen(req, timeout=5)
    except Exception as e:
        print(f"Discord Webhook error: {e}")

try:
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    from ctypes import POINTER
    from comtypes import CLSCTX_ALL
    PYCAW_AVAILABLE = True
except ImportError:
    PYCAW_AVAILABLE = False

tray_icon_instance = None
wake_timer_handle = None

class SchedulerState:
    def __init__(self):
        self.is_scheduled = False
        self.target_time = None
        self.current_action = None
        self.current_mode = None
        self.prevent_sleep_flag = False
        self.notified_5min = False
        self.notified_1min = False
        self.smart_trigger_config = {}
        self.extra_config = {}
        self.smart_current_value = 0.0
        self.smart_consecutive_idle = 0
        self.smart_is_idle = False

state = SchedulerState()
state_lock = threading.Lock()

# Utility Functions
def get_resource_dir():
    # Folder tempat PyInstaller meletakkan file bawaan (UI, icon.ico)
    return getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))

def get_data_dir():
    # Folder tempat menyimpan data user (sekarang disimpan di AppData agar tidak hilang saat update)
    appdata = os.environ.get('APPDATA')
    if appdata:
        base = os.path.join(appdata, "AetherSleep")
    else:
        base = os.path.join(os.path.expanduser("~"), ".aethersleep")
    return base

def get_presets_file():
    return os.path.join(get_data_dir(), "presets.json")

def get_schedule_file():
    return os.path.join(get_data_dir(), "schedule.json")

def get_settings_file():
    return os.path.join(get_data_dir(), "settings.json")

def show_notification(title, message):
    try:
        icon_ico = os.path.join(get_resource_dir(), "icon.ico")
        icon_png = os.path.join(get_data_dir(), "icon.png")
        if not os.path.exists(icon_png) and os.path.exists(icon_ico):
            try:
                os.makedirs(get_data_dir(), exist_ok=True)
                img = Image.open(icon_ico)
                img.save(icon_png, "PNG")
            except Exception as e:
                pass
                
        icon_path = icon_png if os.path.exists(icon_png) else icon_ico
        toast = Notification(app_id="Aether Sleep", title=title, msg=message, icon=icon_path)
        toast.set_audio(audio.Default, loop=False)
        toast.show()
    except Exception:
        pass

ctypes.windll.kernel32.SetThreadExecutionState.argtypes = [ctypes.c_uint32]
ctypes.windll.kernel32.SetThreadExecutionState.restype = ctypes.c_uint32

def prevent_sleep(enable=True):
    """Must be called from the thread that should hold the execution state (background_timer_loop)."""
    ES_CONTINUOUS = 0x80000000
    ES_SYSTEM_REQUIRED = 0x00000001
    if enable:
        result = ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    else:
        result = ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
    if result == 0:
        print(f"SetThreadExecutionState failed: {ctypes.WinError()}")

def execute_os_action(action):
    try:
        import subprocess
        if action == "hibernate":
            ctypes.windll.powrprof.SetSuspendState(True, False, False)
        elif action == "shutdown":
            subprocess.Popen(["shutdown", "/s", "/t", "0"], creationflags=subprocess.CREATE_NO_WINDOW)
        elif action == "sleep":
            ctypes.windll.powrprof.SetSuspendState(False, False, False)
        return True
    except Exception as e:
        print(f"Error executing action: {e}")
        try:
            from winotify import Notification, audio
            notif = Notification(app_id="Aether Sleep", title="Eksekusi Gagal", msg=f"Gagal melakukan {action}: {e}")
            notif.set_audio(audio.Default, loop=False)
            notif.show()
        except:
            pass
        return False

def set_wake_timer(target_datetime):
    global wake_timer_handle
    try:
        kernel32 = ctypes.windll.kernel32
        
        with state_lock:
            if wake_timer_handle:
                kernel32.CancelWaitableTimer(wake_timer_handle)
                kernel32.CloseHandle(wake_timer_handle)
                wake_timer_handle = None

            timer = kernel32.CreateWaitableTimerW(None, True, "AetherSleepWakeTimer")
            if not timer:
                return
                
            diff_seconds = (target_datetime - datetime.now()).total_seconds()
            if diff_seconds <= 0:
                kernel32.CloseHandle(timer)
                return
                
            delay = ctypes.c_longlong(int(-diff_seconds * 10000000))
            kernel32.SetWaitableTimer(timer, ctypes.byref(delay), 0, None, None, True)
            wake_timer_handle = timer
    except Exception as e:
        print(f"Error setting wake timer: {e}")

def parse_wake_time(time_str):
    if not time_str:
        return None
    try:
        hr, mn = map(int, time_str.split(':'))
        now = datetime.now()
        target = now.replace(hour=hr, minute=mn, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        return target
    except Exception as e:
        return None

# Eel API Functions
@eel.expose
def get_system_caps():
    """Returns system capabilities: GPU availability, battery availability."""
    gpu_load = get_gpu_load()
    battery = psutil.sensors_battery()
    return {
        "gpu_available": gpu_load is not None,
        "battery_available": battery is not None,
        "current_gpu": round(gpu_load, 1) if gpu_load is not None else None,
        "current_cpu": round(psutil.cpu_percent(interval=None), 1)
    }

@eel.expose
def set_topmost(topmost):
    try:
        import ctypes.wintypes
        hwnd = ctypes.windll.user32.FindWindowW(None, "Power Timer - Aether Sleep")
        if not hwnd: return
        HWND_TOPMOST = ctypes.wintypes.HWND(-1)
        HWND_NOTOPMOST = ctypes.wintypes.HWND(-2)
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        insert_after = HWND_TOPMOST if topmost else HWND_NOTOPMOST
        ctypes.windll.user32.SetWindowPos(
            ctypes.wintypes.HWND(hwnd), insert_after,
            0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE
        )
    except Exception as e:
        print("Error setting topmost:", e)

@eel.expose
def get_current_state():
    with state_lock:
        if not state.is_scheduled:
            return {"status": "idle"}
        diff = 0
        if state.current_mode == "timer" and state.target_time:
            diff = max(0, (state.target_time - datetime.now()).total_seconds())
        return {
            "status": "running",
            "mode": state.current_mode,
            "action": state.current_action,
            "remaining_seconds": diff,
            "target_time": state.target_time.isoformat() if state.target_time else None,
            "smart_data": {
                "type": state.smart_trigger_config.get("type", "unknown"),
                "threshold": state.smart_trigger_config.get("threshold", 0),
                "duration": state.smart_trigger_config.get("duration", 0),
                "current_value": round(state.smart_current_value, 1),
                "consecutive_idle": state.smart_consecutive_idle,
                "is_idle": state.smart_is_idle
            } if state.current_mode == "smart" else None
        }

@eel.expose
def check_existing_schedule():
    schedule_file = get_schedule_file()
    if os.path.exists(schedule_file):
        try:
            with open(schedule_file, 'r') as f:
                data = json.load(f)
        except Exception:
            try:
                os.remove(schedule_file)
            except: pass
            return None
            
        try:
            with state_lock:
                if data.get("mode") == "timer":
                    tt_str = data.get("target_time")
                    if not tt_str:
                        return None
                    tt = datetime.fromisoformat(tt_str)
                    if tt <= datetime.now():
                        os.remove(schedule_file)
                        return None
                else:
                    tt_str = None
                    
                state.is_scheduled = True
                state.current_action = data.get("action")
                state.current_mode = data.get("mode", "timer")
                state.prevent_sleep_flag = data.get("prevent_sleep", False)
                state.target_time = datetime.fromisoformat(tt_str) if tt_str else None
                
                state.smart_trigger_config = data.get("smart_config", {})
                state.extra_config = data.get("extra_config", {})
                
                if state.target_time:
                    diff = (state.target_time - datetime.now()).total_seconds()
                    state.notified_5min = diff <= 300
                    state.notified_1min = diff <= 60
                else:
                    state.notified_5min = False
                    state.notified_1min = False
                
                return {
                    "action": state.current_action,
                    "target_time": tt_str,
                    "total_duration": data.get("total_duration", 0),
                    "prevent_sleep": state.prevent_sleep_flag,
                    "mode": state.current_mode,
                    "smart_config": state.smart_trigger_config,
                    "extra_config": state.extra_config
                }
        except Exception:
            pass
    return None

@eel.expose
def schedule(minutes, action="hibernate", prevent=True, mode="timer", smart_type="network", smart_threshold=50, smart_duration=5, fade_out=False, wake_time="", discord_webhook=""):
    with state_lock:
        if state.is_scheduled:
            return {"status": "error", "message": "Jadwal sudah aktif."}
        
        state.current_action = action
        state.current_mode = mode
        state.prevent_sleep_flag = prevent
        
        if mode == "smart":
            state.smart_trigger_config = {
                "type": smart_type,
                "threshold": smart_threshold,
                "duration": float(smart_duration) * 60
            }
        else:
            state.smart_trigger_config = {}
        
        state.extra_config = {
            "fade_out": fade_out,
            "wake_time": wake_time,
            "discord_webhook": discord_webhook
        }
        
        if mode == "timer":
            state.target_time = datetime.now() + timedelta(minutes=int(minutes))
            tt_str = state.target_time.isoformat()
            state.notified_5min = int(minutes) < 5
            state.notified_1min = int(minutes) < 1
        else:
            state.target_time = None
            tt_str = None
            state.notified_5min = False
            state.notified_1min = False
            
        state.is_scheduled = True
        # NOTE: prevent_sleep is NOT called here. background_timer_loop owns SetThreadExecutionState.
            
        os.makedirs(get_data_dir(), exist_ok=True)
        try:
            with open(get_schedule_file(), 'w') as f:
                json.dump({
                    "action": state.current_action,
                    "target_time": tt_str,
                    "total_duration": int(minutes) * 60 if mode == "timer" else 0,
                    "prevent_sleep": state.prevent_sleep_flag,
                    "mode": state.current_mode,
                    "smart_config": state.smart_trigger_config,
                    "extra_config": state.extra_config
                }, f)
        except Exception:
            pass
            
    history_msg = f"Menjadwalkan {action.upper()} ({mode.capitalize()})"
    if mode == "timer":
        history_msg += f" untuk {state.target_time.strftime('%H:%M')}"
    elif mode == "smart":
        history_msg += f" (Trigger: {smart_type})"
    activity_history.add_history(history_msg, "schedule", action)
    
    if discord_webhook:
        send_discord_message(discord_webhook, f"⏳ **Aether Sleep**: {history_msg}")
        
    return {"status": "success", "target_time": tt_str}

@eel.expose
def cancel():
    global tray_icon_instance, wake_timer_handle
    webhook = None
    with state_lock:
        if tray_icon_instance:
            tray_icon_instance.title = "Aether Sleep"
        state.is_scheduled = False
        state.target_time = None
        state.current_action = None
        state.current_mode = None
        # NOTE: prevent_sleep is NOT called here. background_timer_loop owns SetThreadExecutionState.
        state.prevent_sleep_flag = False
        
        if wake_timer_handle:
            try:
                ctypes.windll.kernel32.CancelWaitableTimer(wake_timer_handle)
                ctypes.windll.kernel32.CloseHandle(wake_timer_handle)
            except Exception:
                pass
            wake_timer_handle = None
        
        try:
            os.remove(get_schedule_file())
        except Exception:
            pass
            
        webhook = state.extra_config.get("discord_webhook")
        
    activity_history.add_history("Membatalkan jadwal sleep", "cancel")
    if webhook:
        send_discord_message(webhook, "❌ **Aether Sleep**: Jadwal dibatalkan oleh user.")
    
    return {"status": "success"}

def tray_cancel_schedule():
    if state.is_scheduled:
        cancel()
        try:
            if len(eel._websockets) > 0:
                eel.sync_cancel_from_backend()()
        except Exception:
            pass
        show_notification("Jadwal Dibatalkan", "Jadwal timer berhasil dibatalkan dari tray.")
    else:
        show_notification("Info", "Tidak ada jadwal yang sedang aktif.")

# Window Controls
def get_hwnd():
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, "Power Timer - Aether Sleep")
    if hwnd:
        return hwnd
    found = [None]
    def enum_cb(h, _):
        if user32.IsWindowVisible(h):
            length = user32.GetWindowTextLengthW(h)
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(h, buff, length + 1)
                t = buff.value
                if "Power Timer" in t or "Aether Sleep" in t:
                    found[0] = h
                    return False
        return True
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_int, ctypes.c_int)
    user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
    return found[0]

def show_window():
    try:
        hwnd = get_hwnd()
        if hwnd and len(eel._websockets) > 0:
            user32 = ctypes.windll.user32
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9) # SW_RESTORE
            else:
                user32.ShowWindow(hwnd, 5) # SW_SHOW
            user32.SetForegroundWindow(hwnd)
        else:
            eel.show('index.html')
    except Exception as e:
        print("Failed to start/restore window:", e)

@eel.expose
def start_drag():
    hwnd = get_hwnd()
    if hwnd:
        ctypes.windll.user32.ReleaseCapture()
        ctypes.windll.user32.SendMessageW(hwnd, 0x00A1, 2, 0) # WM_NCLBUTTONDOWN, HTCAPTION

@eel.expose
def minimize_window():
    hwnd = get_hwnd()
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 6) # SW_MINIMIZE

@eel.expose
def close_window():
    on_exit(None, None)

@eel.expose
def execute_action(action):
    cancel()
    activity_history.add_history(f"Mengeksekusi aksi: {action.upper()}", "execute", action)
    success = execute_os_action(action)
    if success and action == "shutdown":
        os._exit(0)
    return {"status": "success" if success else "error"}

@eel.expose
def get_presets():
    try:
        with open(get_presets_file(), 'r') as f:
            data = json.load(f)
            if not isinstance(data, list):
                return [15, 30, 45, 60]
            return data
    except Exception:
        return [15, 30, 45, 60]

@eel.expose
def add_preset(minutes):
    presets = get_presets()
    if minutes not in presets:
        presets.append(minutes)
        presets.sort()
        os.makedirs(get_data_dir(), exist_ok=True)
        try:
            with open(get_presets_file(), 'w') as f:
                json.dump(presets, f)
        except Exception:
            pass
    return presets

@eel.expose
def remove_preset(minutes):
    presets = get_presets()
    if minutes in presets:
        presets.remove(minutes)
        os.makedirs(get_data_dir(), exist_ok=True)
        try:
            with open(get_presets_file(), 'w') as f:
                json.dump(presets, f)
        except Exception:
            pass
    return presets

@eel.expose
def get_history():
    return activity_history.get_history()

@eel.expose
def get_stats():
    return activity_history.get_stats()

@eel.expose
def get_setting(key, default_val=None):
    try:
        if os.path.exists(get_settings_file()):
            with open(get_settings_file(), 'r') as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data.get(key, default_val)
        return default_val
    except Exception:
        return default_val

@eel.expose
def save_setting(key, value):
    try:
        os.makedirs(get_data_dir(), exist_ok=True)
        data = {}
        if os.path.exists(get_settings_file()):
            try:
                with open(get_settings_file(), 'r') as f:
                    data = json.load(f)
                    if not isinstance(data, dict):
                        data = {}
            except Exception:
                data = {}
        data[key] = value
        with open(get_settings_file(), 'w') as f:
            json.dump(data, f)
        return True
    except Exception:
        return False

# Background Timer Logic
def background_timer_loop():
    global tray_icon_instance
    
    consecutive_idle_seconds = 0
    non_idle_seconds = 0
    last_net_io = psutil.net_io_counters()
    cpu_history = []
    gpu_history = []
    
    # Prime psutil CPU measurement — first call always returns 0.0 without an interval.
    # Calling it once here ensures subsequent interval=None calls return valid data.
    psutil.cpu_percent(interval=0.1)
    
    fade_started = False
    fade_start_time = None
    initial_volume = 1.0
    fade_duration_secs = 300 # 5 minutes default
    
    keep_awake_active = False  # Tracks whether SetThreadExecutionState is currently held
    
    def trigger_action(action_to_exec, extra_cfg):
        nonlocal keep_awake_active
        if extra_cfg.get("wake_time"):
            target_dt = parse_wake_time(extra_cfg.get("wake_time"))
            if target_dt:
                set_wake_timer(target_dt)
        activity_history.add_history(f"Mengeksekusi aksi: {action_to_exec.upper()}", "execute", action_to_exec)
        
        webhook = extra_cfg.get("discord_webhook")
        if webhook:
            send_discord_message(webhook, f"🚀 **Aether Sleep**: Mengeksekusi {action_to_exec.upper()} sekarang. Sampai jumpa!")
            
        cancel()
        if keep_awake_active:
            prevent_sleep(False)
            keep_awake_active = False
        execute_os_action(action_to_exec)
        if action_to_exec == "shutdown":
            sys.exit(0)
    
    while True:
        try:
            with state_lock:
                is_scheduled = state.is_scheduled
                current_mode = state.current_mode
                target_time = state.target_time
                current_action = state.current_action
                notified_5min = state.notified_5min
                notified_1min = state.notified_1min
                prevent_sleep_flag = state.prevent_sleep_flag
                extra_config = dict(state.extra_config) if state.extra_config else {}
                smart_config = dict(state.smart_trigger_config) if state.smart_trigger_config else {}
                
            # --- Manage keep-awake state from THIS thread only ---
            should_keep_awake = is_scheduled and prevent_sleep_flag
            if should_keep_awake != keep_awake_active:
                prevent_sleep(should_keep_awake)
                keep_awake_active = should_keep_awake
                
            if is_scheduled:
                if current_mode == "timer" and target_time:
                    now = datetime.now()
                    diff = (target_time - now).total_seconds()
                    
                    if diff <= 300 and not notified_5min:
                        show_notification("Peringatan 5 Menit", f"Komputer akan segera {current_action.upper()} dalam 5 menit.")
                        with state_lock:
                            state.notified_5min = True
                        webhook = extra_config.get("discord_webhook")
                        if webhook:
                            send_discord_message(webhook, f"⚠️ **Aether Sleep Peringatan**: PC akan {current_action.upper()} dalam 5 menit!")
                    
                    if diff <= 60 and not notified_1min:
                        show_notification("Peringatan 1 Menit", f"Komputer akan segera {current_action.upper()} dalam 1 menit. Simpan pekerjaan Anda!")
                        with state_lock:
                            state.notified_1min = True
                        
                    if tray_icon_instance:
                        total_secs = int(diff)
                        m = total_secs // 60
                        s = total_secs % 60
                        new_title = f"{m:02d}:{s:02d} - Power Timer"
                        if tray_icon_instance.title != new_title:
                            tray_icon_instance.title = new_title
                        
                    # Audio Fade-Out Logic
                    if extra_config.get("fade_out") and PYCAW_AVAILABLE:
                        if diff <= fade_duration_secs and not fade_started:
                            fade_started = True
                            fade_start_time = now
                            try:
                                devices = AudioUtilities.GetSpeakers()
                                interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                                volume = ctypes.cast(interface, POINTER(IAudioEndpointVolume))
                                initial_volume = volume.GetMasterVolumeLevelScalar()
                            except Exception:
                                pass
                        
                        if fade_started and fade_start_time:
                            elapsed = (now - fade_start_time).total_seconds()
                            ratio = max(0, 1.0 - (elapsed / fade_duration_secs))
                            try:
                                devices = AudioUtilities.GetSpeakers()
                                interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                                volume = ctypes.cast(interface, POINTER(IAudioEndpointVolume))
                                volume.SetMasterVolumeLevelScalar(initial_volume * ratio, None)
                            except Exception:
                                pass
                        
                    if diff <= 0:
                        trigger_action(current_action, extra_config)
                        with state_lock:
                            state.notified_5min = False
                            state.notified_1min = False
                
                elif current_mode == "smart":
                    stype = smart_config.get("type", "unknown")
                    thresh = float(smart_config.get("threshold", 15))
                    dur = float(smart_config.get("duration", 300))
                    
                    is_idle = False
                    current_val = 0.0
                    
                    if stype == "cpu":
                        # Smooth CPU across 3 samples to avoid instant blips resetting the timer
                        raw_cpu = psutil.cpu_percent(interval=None)
                        cpu_history.append(raw_cpu)
                        if len(cpu_history) > 3:
                            cpu_history.pop(0)
                        current_val = sum(cpu_history) / len(cpu_history)
                        if current_val < thresh:
                            is_idle = True
                    elif stype == "gpu":
                        raw_gpu = get_gpu_load()
                        if raw_gpu is not None:
                            gpu_history.append(raw_gpu)
                            if len(gpu_history) > 3:
                                gpu_history.pop(0)
                            current_val = sum(gpu_history) / len(gpu_history)
                        else:
                            current_val = 0.0
                        if current_val < thresh:
                            is_idle = True
                    elif stype == "network":
                        current_net_io = psutil.net_io_counters()
                        bytes_recv = current_net_io.bytes_recv - last_net_io.bytes_recv
                        bytes_sent = current_net_io.bytes_sent - last_net_io.bytes_sent
                        last_net_io = current_net_io
                        total_kbps = (bytes_recv + bytes_sent) / 1024.0
                        current_val = total_kbps
                        if current_val < thresh:
                            is_idle = True
                    elif stype == "battery":
                        battery = psutil.sensors_battery()
                        current_val = float(battery.percent) if battery else 100.0
                        if battery:
                            # Trigger if NOT plugged in AND percentage is below threshold
                            if not battery.power_plugged and current_val <= thresh:
                                is_idle = True
                    
                    if is_idle:
                        consecutive_idle_seconds += 1
                        non_idle_seconds = 0
                        if consecutive_idle_seconds >= dur:
                            trigger_action(current_action, extra_config)
                    else:
                        non_idle_seconds += 1
                        # Tolerance of 5 seconds spike before completely resetting
                        if non_idle_seconds > 5:
                            consecutive_idle_seconds = 0
                    
                    # Store live telemetry for UI poller
                    with state_lock:
                        state.smart_current_value = current_val
                        state.smart_consecutive_idle = consecutive_idle_seconds
                        state.smart_is_idle = is_idle

                    if tray_icon_instance:
                        idle_m = consecutive_idle_seconds // 60
                        idle_s = consecutive_idle_seconds % 60
                        dur_m = int(dur) // 60
                        dur_s = int(dur) % 60
                        unit = "KB/s" if stype == "network" else "%"
                        tag = "IDLE" if is_idle else "BUSY"
                        new_title = f"{stype.upper()} {int(current_val)}{unit} [{tag}] {idle_m:02d}:{idle_s:02d}/{dur_m:02d}:{dur_s:02d}"
                        if tray_icon_instance.title != new_title:
                            tray_icon_instance.title = new_title
            
            # Reset flags if cancelled
            if not is_scheduled:
                with state_lock:
                    state.notified_5min = False
                    state.notified_1min = False
                    state.smart_current_value = 0.0
                    state.smart_consecutive_idle = 0
                    state.smart_is_idle = False
                consecutive_idle_seconds = 0
                non_idle_seconds = 0
                cpu_history.clear()
                gpu_history.clear()
                fade_started = False
                
        except Exception as e:
            print(f"Error in background timer: {e}")
            
        time.sleep(1)

# Main Application Start
if __name__ == '__main__':
    # Single Instance Lock & IPC
    mutex_name = "Global\\AetherSleep_Mutex_v1"
    show_event_names = ["Global\\AetherSleep_ShowEvent_v1", "Local\\AetherSleep_ShowEvent_v1"]
    kernel32 = ctypes.windll.kernel32
    mutex = kernel32.CreateMutexW(None, False, mutex_name)
    last_error = kernel32.GetLastError()
    if last_error == 183: # ERROR_ALREADY_EXISTS
        # Signal the running instance to show/restore its window
        EVENT_MODIFY_STATE = 0x0002
        signaled = False
        for ev_name in show_event_names:
            event = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, ev_name)
            if event:
                kernel32.SetEvent(event)
                kernel32.CloseHandle(event)
                signaled = True
                break
        if not signaled:
            hwnd = get_hwnd()
            if hwnd:
                user32 = ctypes.windll.user32
                if user32.IsIconic(hwnd):
                    user32.ShowWindow(hwnd, 9)
                else:
                    user32.ShowWindow(hwnd, 5)
                user32.SetForegroundWindow(hwnd)
        sys.exit(0)

    # First instance: create the show event and start listener thread
    show_event = None
    for ev_name in show_event_names:
        show_event = kernel32.CreateEventW(None, False, False, ev_name)
        if show_event and kernel32.GetLastError() != 5:
            break

    if show_event:
        def single_instance_listener():
            while True:
                res = kernel32.WaitForSingleObject(show_event, 0xFFFFFFFF)
                if res == 0: # WAIT_OBJECT_0
                    show_window()
        threading.Thread(target=single_instance_listener, daemon=True).start()

    # Initialize Eel with extracted UI folder
    ui_folder = os.path.join(get_resource_dir(), "UI", "extracted")
    eel.init(ui_folder)
    
    # Load initial state from file
    check_existing_schedule()
    
    # Start background timer thread
    threading.Thread(target=background_timer_loop, daemon=True).start()
    
    # Setup System Tray
    icon_img = Image.open(os.path.join(get_resource_dir(), "icon.ico"))

    def on_exit(icon, item):
        icon.stop()
        sys.exit(0)
            
    def tray_thread_func():
        global tray_icon_instance
        menu = pystray.Menu(
            pystray.MenuItem("Buka Aplikasi", lambda i, it: show_window(), default=True),
            pystray.MenuItem("Hapus Jadwal", lambda i, it: tray_cancel_schedule()),
            pystray.MenuItem("Keluar", on_exit)
        )
        tray_icon_instance = pystray.Icon("AetherSleep", icon_img, "Aether Sleep", menu)
        tray_icon_instance.run()

    threading.Thread(target=tray_thread_func, daemon=True).start()
    
    # Start Eel (with block=False, eel doesn't block if we run the server, but we need to keep python alive)
    def close_callback(page, sockets):
        minimize_tray = get_setting('minimizeTray', True)
        if not minimize_tray:
            sys.exit(0)
        
    try:
        eel.start('index.html', size=(900, 600), block=False, close_callback=close_callback)
    except Exception as e:
        print("Failed to start Edge/Chrome", e)
    
    # Keep the main thread alive forever so Eel WebSocket keeps running
    while True:
        eel.sleep(1.0)
