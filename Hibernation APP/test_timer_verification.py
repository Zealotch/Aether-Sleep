import os
import sys
import json
import time
import shutil
import tempfile
import threading
import subprocess as _sp
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timedelta

# Prevent Eel from starting UI
sys.argv.append("--test")
import main
import activity_history
from core.config import APP_VERSION
from core import ipc as _ipc_mod
from core import power as _core_power
from core import storage as _storage
from core.state_machine import SchedulerPhase, SchedulerStateMachine
from core.telemetry import (
    ALL_PHYSICAL_INTERFACE,
    TelemetryCollector,
    find_matching_processes as exact_find_procs,
    is_physical_interface,
)
from core.tray import TrayController, MAX_TRAY_TITLE_LEN
from core.window import is_app_window

# Isolate storage to a temporary directory so tests never pollute real AppData
_test_tmp_dir = Path(tempfile.mkdtemp(prefix="aether_test_"))
activity_history.DATA_DIRECTORY = _test_tmp_dir
activity_history.HISTORY_FILE = _test_tmp_dir / "history.json"
activity_history.STATS_FILE = _test_tmp_dir / "stats.json"
activity_history._migrated = True
main.get_data_dir = lambda: str(_test_tmp_dir)


class MockEel:
    def __init__(self):
        self._websockets = []

    def expose(self, func):
        return func


main.eel = MockEel()
ipc = main.ipc

# Start background timer loop for testing
bg_thread = threading.Thread(target=main.background_timer_loop, daemon=True)
bg_thread.start()

execution_state_calls = []


def mock_set_thread_execution_state(flags):
    execution_state_calls.append((flags, threading.current_thread().name))
    return 0x80000000


main.ctypes.windll.kernel32.SetThreadExecutionState = mock_set_thread_execution_state

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001

print("=== STARTING COMPREHENSIVE V2.0 LEAN-IPC VERIFICATION SUITE ===")

# Test 1: schedule_task() does NOT call SetThreadExecutionState on calling thread
execution_state_calls.clear()
ipc.schedule_task({"minutes": 30, "action": "hibernate", "prevent_sleep": True, "mode": "timer"})
print("1. After schedule_task(30, prevent_sleep=True) from calling thread:")
calling_thread_calls = [c for c in execution_state_calls if c[1] == threading.current_thread().name]
assert len(calling_thread_calls) == 0, f"FAIL: schedule_task() called SetThreadExecutionState on calling thread: {calling_thread_calls}"

time.sleep(1.5)
bg_calls = [c for c in execution_state_calls if c[1] != threading.current_thread().name]
assert len(bg_calls) > 0, "FAIL: background_timer_loop did not call SetThreadExecutionState"
assert bg_calls[-1][0] == (ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
print("   PASS: SetThreadExecutionState called exclusively on background thread.")

# Test 2: cancel_task() sets state, background thread releases keep_awake
execution_state_calls.clear()
ipc.cancel_task()
print("2. After cancel_task():")
assert len([c for c in execution_state_calls if c[1] == threading.current_thread().name]) == 0
time.sleep(1.5)
assert any(c[0] == ES_CONTINUOUS for c in execution_state_calls)
print("   PASS: background_timer_loop released ES_CONTINUOUS.")

# Test 3: Prevent Sleep OFF -> ES_SYSTEM_REQUIRED is NOT called
execution_state_calls.clear()
ipc.schedule_task({"minutes": 30, "action": "hibernate", "prevent_sleep": False, "mode": "timer"})
time.sleep(1.5)
assert not any((c[0] & ES_SYSTEM_REQUIRED) != 0 for c in execution_state_calls)
ipc.cancel_task()
time.sleep(1.5)
print("3. PASS: ES_SYSTEM_REQUIRED was NOT called when prevent_sleep=False.")

# Test 4: Timer completion & single execution
_real_execute_os_action = main.execute_os_action
actions_executed = []


def mock_execute_os_action(action):
    actions_executed.append(action)
    return True


main.execute_os_action = mock_execute_os_action

execution_state_calls.clear()
with main.state_lock:
    main.state.arm_timer(
        action="sleep",
        target_time=datetime.now() + timedelta(seconds=1),
        total_duration=1,
        prevent_sleep=True,
    )

print("4. Testing timer completion & single execution:")
time.sleep(2.5)
assert len(actions_executed) == 1, f"FAIL: Executed {len(actions_executed)} times"
assert main.state.phase == SchedulerPhase.IDLE and not main.state.is_active
time.sleep(1.5)
assert len(actions_executed) == 1
print("   PASS: Action executed exactly 1 time and returned to IDLE.")

# Test 5: Smart Monitoring (CPU & GPU)
print("5. Testing Smart Monitoring (CPU & GPU):")
actions_executed.clear()
ipc.schedule_task({
    "minutes": 0, "action": "sleep", "prevent_sleep": True, "mode": "smart",
    "smart_type": "cpu", "smart_threshold": 99, "smart_duration": 0.0333,
})
time.sleep(3.5)
assert len(actions_executed) == 1, f"FAIL: CPU Smart trigger did not execute: {actions_executed}"

actions_executed.clear()
gpu_load = main.get_gpu_load()
assert gpu_load is not None, "FAIL: GPU load could not be read"
ipc.schedule_task({
    "minutes": 0, "action": "sleep", "prevent_sleep": True, "mode": "smart",
    "smart_type": "gpu", "smart_threshold": max(99, int(gpu_load) + 5), "smart_duration": 0.0333,
})
time.sleep(3.5)
assert len(actions_executed) == 1, f"FAIL: GPU Smart trigger did not execute: {actions_executed}"

ipc.schedule_task({
    "minutes": 0, "action": "sleep", "prevent_sleep": True, "mode": "smart",
    "smart_type": "cpu", "smart_threshold": 5, "smart_duration": 60,
})
time.sleep(1.5)
curr_state = ipc.get_state()
assert curr_state["phase"] == "monitoring" and curr_state["smart_data"] is not None
ipc.cancel_task()
time.sleep(1.2)
print("   PASS: CPU & GPU Smart Monitoring and live telemetry verified.")

# Test 6: Input Validation in schedule_task()
print("6. Testing schedule_task() input validation:")
assert ipc.schedule_task({"minutes": "", "action": "sleep", "mode": "timer"})["status"] == "error"
assert ipc.schedule_task({"minutes": 0, "action": "sleep", "mode": "timer"})["status"] == "error"
assert ipc.schedule_task({"minutes": 10, "action": "invalid_action", "mode": "timer"})["status"] == "error"
assert ipc.schedule_task({"minutes": 0, "action": "sleep", "mode": "smart", "smart_type": "cpu", "smart_threshold": 150, "smart_duration": 5})["status"] == "error"
assert ipc.schedule_task({"minutes": 0, "action": "sleep", "mode": "smart", "smart_type": "cpu", "smart_threshold": 15, "smart_duration": 0})["status"] == "error"
assert ipc.schedule_task({"minutes": 10, "action": "sleep", "mode": "timer", "wake_time": "99:99"})["status"] == "error"
print("   PASS: Invalid inputs rejected cleanly.")

# Test 7: Auto-Wake preservation & no fake cancel log on execution
print("7. Testing Auto-Wake preservation & no fake cancel log:")
wake_active_during_exec = []
orig_set_wake = main.set_wake_timer
orig_close_wake = main._close_wake_timer_unlocked

main.set_wake_timer = lambda dt: (setattr(main, "wake_timer_handle", 123456) or True)
main._close_wake_timer_unlocked = lambda: setattr(main, "wake_timer_handle", None)


def mock_exec_check_wake(action):
    wake_active_during_exec.append(main.wake_timer_handle is not None)
    actions_executed.append(action)
    return True


main.execute_os_action = mock_exec_check_wake
cancels_before = activity_history.get_stats()["cancels"]
actions_executed.clear()
with main.state_lock:
    main.state.arm_timer(
        action="sleep",
        target_time=datetime.now() + timedelta(seconds=1),
        total_duration=1,
        prevent_sleep=True,
        extra_config={"wake_time": "07:00", "fade_out": False},
    )

time.sleep(2.5)
assert wake_active_during_exec == [True]
assert main.wake_timer_handle is None
assert activity_history.get_stats()["cancels"] == cancels_before
main.set_wake_timer = orig_set_wake
main._close_wake_timer_unlocked = orig_close_wake
main.execute_os_action = mock_execute_os_action
print("   PASS: Auto-Wake preserved during suspend and no fake cancel logged.")

# Test 8: restore_persisted_schedule() live state & stale smart discard
print("8. Testing restore_persisted_schedule() live state & stale smart discard:")
ipc.schedule_task({"minutes": 0, "action": "sleep", "mode": "smart", "smart_type": "network", "smart_threshold": 50, "smart_duration": 5})
live = ipc.restore_persisted_schedule()
assert live is not None and live["mode"] == "smart"
assert not os.path.exists(main.get_schedule_file())
ipc.cancel_task()

with open(main.get_schedule_file(), "w", encoding="utf-8") as f:
    json.dump({"mode": "smart", "action": "hibernate", "smart_config": {"type": "cpu"}}, f)
assert ipc.restore_persisted_schedule() is None
assert not os.path.exists(main.get_schedule_file())
print("   PASS: Live state returned and stale smart schedule discarded.")

# Test 9: Lifetime stats exceed MAX_ENTRIES = 100
print("9. Testing activity_history lifetime stats beyond 100 entries:")
stats_tmp = _test_tmp_dir / "stats_test"
activity_history.DATA_DIRECTORY = stats_tmp
activity_history.HISTORY_FILE = stats_tmp / "history.json"
activity_history.STATS_FILE = stats_tmp / "stats.json"
for i in range(115):
    activity_history.add_history(f"Executed HIBERNATE #{i}", "execute", "hibernate")
assert len(activity_history.get_history()) == 100
assert activity_history.get_stats()["hibernations"] == 115
print("   PASS: History capped at 100 while lifetime stats kept 115.")

# Test 10: Target Clock (HH:MM) scheduling
print("10. Testing Target Clock (HH:MM) scheduling:")
future_clock = (datetime.now() + timedelta(minutes=20)).strftime("%H:%M")
res_clk = ipc.schedule_task({"minutes": 0, "action": "sleep", "prevent_sleep": True, "mode": "timer", "target_clock": future_clock})
assert res_clk["status"] == "success" and res_clk["total_duration"] > 60
assert ipc.get_state()["phase"] == "armed"
ipc.cancel_task()
assert ipc.schedule_task({"minutes": 0, "action": "sleep", "mode": "timer", "target_clock": "25:99"})["status"] == "error"
print("   PASS: Target clock scheduled and validated cleanly.")

# Test 11: Grace Period + Cancel + Snooze + Execute Now (never locked)
print("11. Testing Pre-Action Grace Period: Cancel, Snooze +15m, and Execute Now:")
actions_executed.clear()
execution_state_calls.clear()
with main.state_lock:
    main.state.arm_timer("sleep", datetime.now() + timedelta(seconds=1), 1, prevent_sleep=True, grace_seconds=10)
time.sleep(2.2)
assert ipc.get_state()["phase"] == "grace" and len(actions_executed) == 0
assert ipc.cancel_task()["status"] == "success"
assert ipc.get_state()["phase"] == "idle"
time.sleep(1.3)
assert len(actions_executed) == 0 and any(c[0] == ES_CONTINUOUS for c in execution_state_calls)

actions_executed.clear()
with main.state_lock:
    main.state.arm_timer("sleep", datetime.now() + timedelta(seconds=1), 1, prevent_sleep=True, grace_seconds=5)
time.sleep(2.2)
assert ipc.get_state()["phase"] == "grace" and len(actions_executed) == 0
snz = ipc.snooze_task(15)
assert snz["status"] == "success" and snz["mode"] == "timer"
assert ipc.get_state()["phase"] == "armed" and ipc.get_state()["remaining_seconds"] > 800
ipc.cancel_task()

actions_executed.clear()
with main.state_lock:
    main.state.arm_timer("sleep", datetime.now() + timedelta(seconds=1), 1, prevent_sleep=True, grace_seconds=10)
time.sleep(2.2)
assert ipc.get_state()["phase"] == "grace"
assert ipc.execute_grace_now()["status"] == "success"
time.sleep(0.8)
assert len(actions_executed) == 1 and ipc.get_state()["phase"] == "idle"
print("   PASS: Grace Period Cancel, Snooze +15m, and Execute Now all verified without locking.")

# Test 12: Process Watcher Smart Trigger
print("12. Testing Process Watcher Smart Trigger:")
orig_find_proc = main._find_matching_processes
proc_running_flag = [True]
main._find_matching_processes = lambda spec: 1 if proc_running_flag[0] else 0
actions_executed.clear()
assert ipc.schedule_task({
    "minutes": 0, "action": "sleep", "prevent_sleep": True, "mode": "smart",
    "smart_type": "process", "smart_duration": 0.0333, "smart_extra": {"process_name": "render_app.exe"},
})["status"] == "success"
time.sleep(2.5)
assert len(actions_executed) == 0 and ipc.get_state()["smart_data"]["is_idle"] is False
proc_running_flag[0] = False
time.sleep(5.0)
assert len(actions_executed) == 1
main._find_matching_processes = orig_find_proc
print("   PASS: Process Watcher waits while process runs and triggers on exit.")

# Test 13: Combined Multi-Condition (AND) Smart Trigger
print("13. Testing Combined Multi-Condition (AND) Smart Trigger:")
orig_cpu_pct = main.psutil.cpu_percent
orig_get_gpu = main.get_gpu_load
mock_cpu_val = [5.0]
mock_gpu_val = [85.0]
main.psutil.cpu_percent = lambda interval=None: mock_cpu_val[0]
main.get_gpu_load = lambda: mock_gpu_val[0]
actions_executed.clear()
assert ipc.schedule_task({
    "minutes": 0, "action": "sleep", "prevent_sleep": True, "mode": "smart",
    "smart_type": "combined", "smart_duration": 0.0333,
    "smart_extra": {"use_cpu": True, "use_gpu": True, "use_network": False, "cpu": 15, "gpu": 15, "network": 50},
})["status"] == "success"
time.sleep(2.5)
assert len(actions_executed) == 0 and ipc.get_state()["smart_data"]["is_idle"] is False
mock_gpu_val[0] = 4.0
time.sleep(4.5)
assert len(actions_executed) == 1
main.psutil.cpu_percent = orig_cpu_pct
main.get_gpu_load = orig_get_gpu
print("   PASS: Combined AND requires all enabled sensors below threshold.")

# Test 14: OS actions (lock & display_off)
print("14. Testing lock & display_off actions:")
lock_calls = []
post_calls = []
orig_lock = main.ctypes.windll.user32.LockWorkStation
orig_post = main.ctypes.windll.user32.PostMessageW
main.ctypes.windll.user32.LockWorkStation = lambda: (lock_calls.append(True) or 1)
main.ctypes.windll.user32.PostMessageW = lambda h, m, w, l: (post_calls.append((h, m, w, l)) or 1)
assert "lock" in main.VALID_ACTIONS and "display_off" in main.VALID_ACTIONS
assert ipc.schedule_task({"minutes": 10, "action": "lock", "mode": "timer"})["status"] == "success"
ipc.cancel_task()
assert ipc.schedule_task({"minutes": 10, "action": "display_off", "mode": "timer"})["status"] == "success"
ipc.cancel_task()
assert _real_execute_os_action("lock") is True and len(lock_calls) == 1
assert _real_execute_os_action("display_off") is True and post_calls == [(0xFFFF, 0x0112, 0xF170, 2)]
main.ctypes.windll.user32.LockWorkStation = orig_lock
main.ctypes.windll.user32.PostMessageW = orig_post
print("   PASS: lock and display_off validated and invoke Win32 APIs properly.")

# Test 15: Windows Autostart via update_settings({"autostart": ...})
print("15. Testing Windows Autostart via update_settings():")
_fake_reg = {}


class _FakeKey:
    def __enter__(self): return self
    def __exit__(self, *a): pass


orig_winreg = main.winreg


class _MockWinreg:
    HKEY_CURRENT_USER = 1
    KEY_READ = 1
    KEY_SET_VALUE = 2
    REG_SZ = 1
    def OpenKey(self, root, path, res, access): return _FakeKey()
    def QueryValueEx(self, key, name):
        if name not in _fake_reg:
            raise FileNotFoundError(name)
        return (_fake_reg[name], 1)
    def SetValueEx(self, key, name, res, typ, val): _fake_reg[name] = val
    def DeleteValue(self, key, name):
        if name not in _fake_reg:
            raise FileNotFoundError(name)
        del _fake_reg[name]


main.winreg = _MockWinreg()
assert ipc.get_bootstrap()["autostart"] is False
r_as = ipc.update_settings({"autostart": True})
assert r_as["status"] == "success" and r_as["autostart"] is True
assert "--minimized" in _fake_reg[main.AUTOSTART_VALUE_NAME]
assert ipc.update_settings({"autostart": False})["autostart"] is False
main.winreg = orig_winreg
print("   PASS: Autostart registry toggle works via update_settings().")

# Test 16: AudioFadeController fade & restore
print("16. Testing AudioFadeController fade & restore:")
from core.power import AudioFadeController
_mock_vol_level = [0.8]


class _MockVolEndpoint:
    def GetMasterVolumeLevelScalar(self): return _mock_vol_level[0]
    def SetMasterVolumeLevelScalar(self, val, ctx): _mock_vol_level[0] = round(float(val), 4)


fade_ctrl = AudioFadeController(endpoint_factory=lambda: _MockVolEndpoint())
t0 = datetime.now()
fade_ctrl.step(t0, diff=100.0, fade_duration_secs=300.0)
fade_ctrl.step(t0 + timedelta(seconds=50), diff=50.0, fade_duration_secs=300.0)
assert 0.35 <= _mock_vol_level[0] <= 0.45
fade_ctrl.restore()
assert _mock_vol_level[0] == 0.8 and fade_ctrl.fade_started is False
print("   PASS: AudioFadeController ramps volume and restores cleanly.")

# Test 17: Atomic settings patch & presets CRUD via lean IPC
print("17. Testing update_settings() & mutate_presets():")
assert ipc.update_settings({"theme": "emerald", "dryRun": False})["status"] == "success"
assert _storage.get_setting(main.get_data_dir(), "theme") == "emerald"
r_add = ipc.mutate_presets("add", 90)
assert r_add["status"] == "success" and 90 in r_add["presets"]
r_rem = ipc.mutate_presets("remove", 90)
assert r_rem["status"] == "success" and 90 not in r_rem["presets"]
print("   PASS: update_settings and mutate_presets round-trip cleanly.")

# Test 18: Saved Profiles CRUD + get_bootstrap() + missing NIC fallback
print("18. Testing mutate_profile() & get_bootstrap() (incl. missing NIC fallback):")
ipc.update_settings({"networkInterface": "GhostAdapter_999"})
boot = ipc.get_bootstrap()
assert boot["app_version"] == APP_VERSION
assert boot["settings"]["networkInterface"] == ALL_PHYSICAL_INTERFACE, f"FAIL: Missing NIC did not fall back: {boot['settings']}"
assert "capabilities" in boot and "network_interfaces" in boot and len(boot["profiles"]) >= 3
saved_p = ipc.mutate_profile("save", {"name": "Tes Malam", "action_value": "sleep_timer", "minutes": 25})
assert saved_p["status"] == "success"
new_prof = [p for p in saved_p["profiles"] if p["name"] == "Tes Malam"]
assert len(new_prof) == 1 and new_prof[0]["minutes"] == 25
del_p = ipc.mutate_profile("delete", new_prof[0]["id"])
assert del_p["status"] == "success" and all(p["name"] != "Tes Malam" for p in del_p["profiles"])
print("   PASS: Profiles CRUD, get_bootstrap(), and missing NIC fallback verified.")

# Test 19: get_insights(load/clear) preserves lifetime stats + get_diagnostics()
print("19. Testing get_insights() & get_diagnostics():")
activity_history.add_history("Executed: Sleep", "execute", "sleep")
ins_before = ipc.get_insights("load")
assert ins_before["stats"]["actions"]["sleep"] >= 1
assert ipc.get_insights("clear", reset_stats=False)["status"] == "success"
ins_after = ipc.get_insights("load")
assert len(ins_after["history"]) == 0 and ins_after["stats"]["hibernations"] == ins_before["stats"]["hibernations"]
diag = ipc.get_diagnostics()
assert isinstance(diag, dict) and isinstance(diag.get("items"), list) and len(diag["items"]) >= 3
print("   PASS: get_insights() keeps lifetime stats and get_diagnostics() works.")

# Test 20: AudioFadeController post-resume retry recovery
print("20. Testing AudioFadeController post-resume retry recovery:")
_retry_attempts = [0]
_retry_vol = [0.2]


class _FlakyVolEndpoint:
    def GetMasterVolumeLevelScalar(self): return 0.75
    def SetMasterVolumeLevelScalar(self, val, ctx):
        _retry_attempts[0] += 1
        if _retry_attempts[0] == 1:
            raise OSError("Audio driver waking up")
        _retry_vol[0] = round(float(val), 4)


retry_ctrl = AudioFadeController(endpoint_factory=lambda: _FlakyVolEndpoint())
retry_ctrl.fade_started = True
retry_ctrl.initial_volume = 0.75
retry_ctrl.restore(retry_on_resume=True)
time.sleep(1.9)
assert _retry_vol[0] == 0.75
print("   PASS: AudioFadeController recovered volume on post-resume retry.")

# Test 21: Gevent-safe _state_dirty push signaling
print("21. Testing gevent-safe _state_dirty push signaling:")
pushed_payloads = []
main.eel._websockets = ["mock_ws"]
main.eel.on_backend_state = lambda payload: (lambda: pushed_payloads.append(payload))
main._state_dirty.clear()
ipc.schedule_task({"minutes": 10, "action": "sleep", "prevent_sleep": False, "mode": "timer"})
assert main._state_dirty.is_set() and len(pushed_payloads) == 0
assert main._flush_dirty_state_on_main_thread() is True
assert len(pushed_payloads) == 1 and pushed_payloads[0]["phase"] == "armed"
ipc.cancel_task()
main._flush_dirty_state_on_main_thread()
main.eel._websockets = []
print("   PASS: _state_dirty defers WebSocket push strictly to main gevent thread.")

# Test 22: TrayController.set_title() safe 120-char truncation
print("22. Testing TrayController.set_title() 120-char truncation:")
tc = TrayController(lambda: None, lambda m, a: None, lambda: None, lambda: None, lambda: None)
safe_title = tc.set_title("A" * 180)
assert len(safe_title) == MAX_TRAY_TITLE_LEN and safe_title.endswith("...")
print("   PASS: Long tray title truncated safely.")

# Test 23: Backend core.i18n 10 languages & structured diagnostics keys
print("23. Testing core.i18n 10-language coverage & diagnostics keys:")
from core import i18n as core_i18n
assert len(core_i18n.SUPPORTED_LANGS) == 10
for lc in core_i18n.SUPPORTED_LANGS:
    assert core_i18n.tr(lc, "tray_open") != "tray_open"
    assert core_i18n.action_label(lc, "hibernate") != "act_hibernate"
assert all("label_key" in it and "detail_key" in it for it in ipc.get_diagnostics()["items"])
print("   PASS: All 10 backend languages and structured diagnostics keys verified.")

# Test 24: backup_data(export/import) round-trip
print("24. Testing backup_data(export/import) round-trip:")
ipc.update_settings({"language": "es"})
bkp = ipc.backup_data("export")
assert bkp["app"] == "AetherSleep" and bkp["app_version"] == APP_VERSION and bkp["settings"]["language"] == "es"
ipc.update_settings({"language": "en"})
imp = ipc.backup_data("import", bkp)
assert imp["status"] == "success" and _storage.get_setting(main.get_data_dir(), "language") == "es"
ipc.update_settings({"language": "en"})
print("   PASS: Export/Import backup restores settings cleanly.")

# Test 25: Custom Grace Period (15s/60s) & custom fade_duration_minutes (1/3/5m)
print("25. Testing custom Grace Period & Audio Fade-Out duration:")
assert ipc.schedule_task({"minutes": 15, "action": "sleep", "mode": "timer", "grace_seconds": 60, "fade_out": True, "fade_duration_minutes": 3})["status"] == "success"
with main.state_lock:
    assert main.state.grace_seconds == 60 and main.state.extra_config["fade_duration_minutes"] == 3
ipc.cancel_task()
assert ipc.schedule_task({"minutes": 15, "action": "sleep", "mode": "timer", "grace_seconds": 15, "fade_out": True, "fade_duration_minutes": 99})["status"] == "success"
with main.state_lock:
    assert main.state.extra_config["fade_duration_minutes"] == 30
ipc.cancel_task()
print("   PASS: Custom grace_seconds and fade_duration_minutes clamped cleanly.")

# Test 26: backup_data("reset") resets settings & presets while preserving lifetime stats
print("26. Testing backup_data('reset') preserves lifetime stats:")
ipc.update_settings({"theme": "ruby"})
ipc.mutate_presets("add", 120)
stats_before_reset = activity_history.get_stats()["hibernations"]
rst = ipc.backup_data("reset")
assert rst["status"] == "success"
assert _storage.get_setting(main.get_data_dir(), "theme") is None
assert 120 not in _storage.get_presets(main.get_data_dir())
assert activity_history.get_stats()["hibernations"] == stats_before_reset
print("   PASS: Reset cleared settings & presets while keeping lifetime stats.")

# Test 27: window_action("check_updates") semver comparison
print("27. Testing window_action('check_updates') semver comparison:")
orig_urlopen = _ipc_mod.urllib.request.urlopen


class _MockResp:
    def __init__(self, payload): self._data = json.dumps(payload).encode("utf-8")
    def read(self): return self._data
    def __enter__(self): return self
    def __exit__(self, *a): pass


_ipc_mod.urllib.request.urlopen = lambda req, timeout=4: _MockResp({"tag_name": "v2.1.0", "html_url": "https://github.com/Zealotch/Aether-Sleep/releases/tag/v2.1.0"})
up_newer = ipc.window_action("check_updates")
assert up_newer["status"] == "ok" and up_newer["update_available"] is True and up_newer["latest_version"] == "2.1.0"
_ipc_mod.urllib.request.urlopen = lambda req, timeout=4: _MockResp({"tag_name": "v2.0.0", "html_url": "https://github.com/Zealotch/Aether-Sleep/releases/tag/v2.0.0"})
assert ipc.window_action("check_updates")["update_available"] is False
_ipc_mod.urllib.request.urlopen = lambda req, timeout=4: (_ for _ in ()).throw(OSError("offline"))
assert ipc.window_action("check_updates")["status"] == "error"
_ipc_mod.urllib.request.urlopen = orig_urlopen
print("   PASS: Semver update check and offline error handling verified.")

# Test 28: window_action("open_url") allowlist validation
print("28. Testing window_action('open_url') allowlist:")
orig_wb_open = _ipc_mod.webbrowser.open
opened_urls = []
_ipc_mod.webbrowser.open = lambda u: (opened_urls.append(u) or True)
assert ipc.window_action("open_url", "https://github.com/Zealotch/Aether-Sleep")["status"] == "success"
assert ipc.window_action("open_url", "https://github.com/Zealotch/Aether-Sleep/releases")["status"] == "success"
assert ipc.window_action("open_url", "https://evil.example.com")["status"] == "error"
assert ipc.window_action("open_url", "javascript:alert(1)")["status"] == "error"
assert len(opened_urls) == 2
_ipc_mod.webbrowser.open = orig_wb_open
print("   PASS: open_url allowlist verified.")

# Test 29: Explicit SchedulerStateMachine phase transitions & illegal transition guard
print("29. Testing SchedulerStateMachine explicit phase transitions:")
sm = SchedulerStateMachine()
assert sm.phase == SchedulerPhase.IDLE and not hasattr(sm, "is_scheduled")
illegal_caught = False
try:
    sm.transition_to(SchedulerPhase.EXECUTING)
except ValueError:
    illegal_caught = True
assert illegal_caught
sm.arm_timer("sleep", datetime.now() + timedelta(minutes=5), 300, grace_seconds=30)
assert sm.phase == SchedulerPhase.ARMED
assert sm.enter_grace() is True and sm.phase == SchedulerPhase.GRACE_COUNTDOWN
entered, was_grace = sm.begin_executing()
assert entered and was_grace and sm.phase == SchedulerPhase.EXECUTING
sm.finish_execution(success=False)
assert sm.phase == SchedulerPhase.IDLE and sm.last_abort_reason == "action_failed"
print("   PASS: State machine enforces transitions with zero legacy shims.")

# Test 30: Wake-after-stale-expiry guard (diff < -60s)
print("30. Testing wake-after-stale-expiry guard (diff < -60s):")
actions_executed.clear()
execution_state_calls.clear()
ipc.schedule_task({"minutes": 10, "action": "shutdown", "prevent_sleep": True, "mode": "timer"})
time.sleep(1.3)
with main.state_lock:
    main.state.target_time = datetime.now() - timedelta(seconds=120)
time.sleep(1.5)
assert len(actions_executed) == 0
assert main.state.phase == SchedulerPhase.IDLE and main.state.last_abort_reason == "stale_wake"
assert not os.path.exists(main.get_schedule_file())
assert any(c[0] == ES_CONTINUOUS for c in execution_state_calls)
print("   PASS: Stale expired schedule (>60s overdue) aborted safely.")

# Test 31: MONITORING sleep/suspend tick-gap guard (raw_dt > 10s)
print("31. Testing MONITORING sleep/suspend tick-gap guard (raw_dt > 10s):")
orig_mono = main._monotonic
orig_cpu_m = main.psutil.cpu_percent
fake_mono = [1000.0]
main._monotonic = lambda: fake_mono[0]
main.psutil.cpu_percent = lambda interval=None: 1.0
actions_executed.clear()
ipc.schedule_task({"minutes": 0, "action": "sleep", "prevent_sleep": True, "mode": "smart", "smart_type": "cpu", "smart_threshold": 50, "smart_duration": 0.0667})
time.sleep(1.2)
fake_mono[0] += 1.5
time.sleep(1.2)
fake_mono[0] += 1.5
time.sleep(1.2)
assert ipc.get_state()["smart_data"]["consecutive_idle"] >= 1
fake_mono[0] += 25.0
time.sleep(1.3)
assert len(actions_executed) == 0 and ipc.get_state()["smart_data"]["consecutive_idle"] == 0
ipc.cancel_task()
main._monotonic = orig_mono
main.psutil.cpu_percent = orig_cpu_m
time.sleep(1.2)
print("   PASS: Tick gap >10s in MONITORING reset idle counter.")

# Test 32: Runtime Dry-Run Mode
print("32. Testing Runtime Dry-Run Mode:")
actions_executed.clear()
execution_state_calls.clear()
ipc.schedule_task({"minutes": 5, "action": "shutdown", "prevent_sleep": True, "mode": "timer", "dry_run": True})
time.sleep(1.3)
with main.state_lock:
    main.state.target_time = datetime.now() + timedelta(seconds=0.5)
time.sleep(2.0)
assert len(actions_executed) == 0
assert main.state.phase == SchedulerPhase.IDLE and main.state.last_abort_reason == "dry_run_completed"
assert any(c[0] == ES_CONTINUOUS for c in execution_state_calls)
assert any("DRY-RUN:" in h["message"] for h in activity_history.get_history())
# Also verify live toggling dryRun ON mid-ARMED overrides active schedule safely
actions_executed.clear()
ipc.schedule_task({"minutes": 5, "action": "shutdown", "prevent_sleep": True, "mode": "timer", "dry_run": False})
assert main.state.dry_run is False
ipc.update_settings({"dryRun": True})
assert main.state.dry_run is True and ipc.get_state()["dry_run"] is True
with main.state_lock:
    main.state.target_time = datetime.now() + timedelta(seconds=0.5)
time.sleep(2.0)
assert len(actions_executed) == 0 and main.state.last_abort_reason == "dry_run_completed"
ipc.update_settings({"dryRun": False})
print("   PASS: Dry-Run (including live mid-schedule toggle) completed safely with 0 OS calls.")

# Test 33: EXECUTING failure path & pre-suspend cleanup ordering
print("33. Testing EXECUTING failure path & pre-suspend cleanup ordering:")
pre_exec_checks = []


def mock_failing_exec(action):
    lock_free = main.state_lock.acquire(blocking=False)
    if lock_free:
        main.state_lock.release()
    pre_exec_checks.append({
        "phase": main.state.phase,
        "lock_free": lock_free,
        "schedule_exists": os.path.exists(main.get_schedule_file()),
        "es_released": any(c[0] == ES_CONTINUOUS for c in execution_state_calls),
    })
    return False


main.execute_os_action = mock_failing_exec
execution_state_calls.clear()
ipc.schedule_task({"minutes": 5, "action": "hibernate", "prevent_sleep": True, "mode": "timer", "dry_run": False})
time.sleep(1.3)
execution_state_calls.clear()
with main.state_lock:
    main.state.target_time = datetime.now() + timedelta(seconds=0.5)
time.sleep(2.0)
assert len(pre_exec_checks) == 1
assert pre_exec_checks[0]["phase"] == SchedulerPhase.EXECUTING
assert pre_exec_checks[0]["lock_free"] is True, "FAIL: state_lock was STILL HELD while execute_os_action ran!"
assert pre_exec_checks[0]["schedule_exists"] is False and pre_exec_checks[0]["es_released"] is True
assert main.state.phase == SchedulerPhase.IDLE and main.state.last_abort_reason == "action_failed"

main.execute_os_action = lambda a: (_ for _ in ()).throw(RuntimeError("Simulated Win32 failure"))
ipc.schedule_task({"minutes": 5, "action": "sleep", "prevent_sleep": True, "mode": "timer", "dry_run": False})
with main.state_lock:
    main.state.target_time = datetime.now() + timedelta(seconds=0.5)
time.sleep(2.0)
assert main.state.phase == SchedulerPhase.IDLE and main.state.last_abort_reason == "action_failed"
main.execute_os_action = mock_execute_os_action
print("   PASS: Pre-suspend ordering & action_failed recovery verified.")

# Test 34: Origin-aware Snooze from MONITORING -> GRACE_COUNTDOWN -> MONITORING cooldown
print("34. Testing origin-aware Snooze from MONITORING:")
orig_cpu_snz = main.psutil.cpu_percent
main.psutil.cpu_percent = lambda interval=None: 1.0
actions_executed.clear()
execution_state_calls.clear()
assert ipc.schedule_task({
    "minutes": 0, "action": "sleep", "prevent_sleep": True, "mode": "smart",
    "smart_type": "cpu", "smart_threshold": 50, "smart_duration": 0.0333, "grace_seconds": 10,
})["status"] == "success"
time.sleep(3.2)
assert ipc.get_state()["phase"] == "grace" and main.state.grace_origin == SchedulerPhase.MONITORING
snz_m = ipc.snooze_task(15)
assert snz_m["status"] == "success" and snz_m["mode"] == "smart" and main.state.phase == SchedulerPhase.MONITORING
time.sleep(1.5)
st_cool = ipc.get_state()
assert st_cool["smart_data"]["consecutive_idle"] == 0 and st_cool["snooze_remaining"] > 800
assert not any(c[0] == ES_CONTINUOUS for c in execution_state_calls)
with main.state_lock:
    main.state.monitoring_snooze_until = datetime.now() - timedelta(seconds=1)
time.sleep(4.2)
assert main.state.phase == SchedulerPhase.GRACE_COUNTDOWN
ipc.cancel_task()
main.psutil.cpu_percent = orig_cpu_snz
time.sleep(1.2)
print("   PASS: Origin-aware Snooze cooldown & resume verified.")

# Test 35: TelemetryCollector warmup tick & Single-Producer isolation
print("35. Testing TelemetryCollector warmup tick & Single-Producer isolation:")
cpu_call_count = [0]
fake_t = [100.0]


class _FakePsutil:
    NoSuchProcess = Exception
    AccessDenied = PermissionError
    ZombieProcess = LookupError

    def __init__(self, nics, procs=None):
        self.nics = nics
        self.procs = procs or []
        self.proc_iter_calls = 0

    def cpu_percent(self, interval=None):
        cpu_call_count[0] += 1
        return 42.0

    def net_io_counters(self, pernic=False): return self.nics
    def sensors_battery(self): return None
    def process_iter(self, attrs=None):
        self.proc_iter_calls += 1
        return [SimpleNamespace(info={"name": n}) for n in self.procs]


fp = _FakePsutil({"Wi-Fi": SimpleNamespace(bytes_recv=1000, bytes_sent=500)})
tc_col = TelemetryCollector(psutil_fn=lambda: fp, gpu_fn=lambda: 20.0, monotonic_fn=lambda: fake_t[0])
assert tc_col.sample_once().warmed_up is False
fake_t[0] += 1.0
fp.nics["Wi-Fi"] = SimpleNamespace(bytes_recv=1000 + 102400, bytes_sent=500)
snap1 = tc_col.sample_once()
assert snap1.warmed_up is True and snap1.cpu_avg == 42.0 and 99.0 <= snap1.net_avg_kbps <= 101.0
tc_col.set_monitoring_active(True)
calls_before_ui = cpu_call_count[0]
fake_t[0] += 5.0
assert tc_col.get_live_sensor_view("cpu")["value"] == 42.0 and cpu_call_count[0] == calls_before_ui
print("   PASS: Warmup tick discarded & Single-Producer prevented CPU collision.")

# Test 36: NIC filter, 10s rolling avg, anti-negative-delta & missing NIC guard
print("36. Testing NIC filter, 10s rolling avg, anti-negative-delta, and missing NIC:")
assert is_physical_interface("Wi-Fi") is True and is_physical_interface("Ethernet") is True
for virt in ("Loopback Pseudo-Interface 1", "vEthernet (WSL)", "Wintun Userspace Tunnel", "WireGuard Tunnel", "Tailscale", "ZeroTier One", "TAP-Windows Adapter V9", "Company VPN"):
    assert is_physical_interface(virt) is False

fp2 = _FakePsutil({
    "Wi-Fi": SimpleNamespace(bytes_recv=0, bytes_sent=0),
    "WireGuard Tunnel": SimpleNamespace(bytes_recv=0, bytes_sent=0),
})
fake_t2 = [200.0]
tc_net = TelemetryCollector(psutil_fn=lambda: fp2, gpu_fn=lambda: None, monotonic_fn=lambda: fake_t2[0], net_window=10)
tc_net.sample_once()
fake_t2[0] += 1.0
fp2.nics["Wi-Fi"] = SimpleNamespace(bytes_recv=10 * 1024, bytes_sent=0)
fp2.nics["WireGuard Tunnel"] = SimpleNamespace(bytes_recv=9999999, bytes_sent=0)
assert 9.5 <= tc_net.sample_once().net_avg_kbps <= 10.5
fake_t2[0] += 1.0
fp2.nics["Wi-Fi"] = SimpleNamespace(bytes_recv=512, bytes_sent=0)
assert 9.5 <= tc_net.sample_once().net_avg_kbps <= 10.5
fake_t2[0] += 1.0
fp2.nics["Wi-Fi"] = SimpleNamespace(bytes_recv=512 + 100 * 1024, bytes_sent=0)
assert 54.0 <= tc_net.sample_once().net_avg_kbps <= 56.0
tc_net.set_network_interface("Ethernet 2")
tc_net.sample_once()
fake_t2[0] += 1.0
s_miss = tc_net.sample_once()
assert s_miss.interface_available is False
assert main._evaluate_smart_sensors({"type": "network", "threshold": 50}, s_miss)[0] is False
print("   PASS: NIC filter, anti-negative-delta, 10s rolling avg & missing NIC verified.")

# Test 37: Exact Process Watcher match & zero unnecessary process scanning
print("37. Testing exact Process Watcher match & rate-limited scanning:")
fp3 = _FakePsutil({"Wi-Fi": SimpleNamespace(bytes_recv=0, bytes_sent=0)}, procs=["Code.exe", "vscode_helper.exe", "codec.exe", "ffmpeg.exe"])
assert exact_find_procs("code", psutil_mod=fp3) == 1
assert exact_find_procs("code.exe, ffmpeg", psutil_mod=fp3) == 2
fp3.proc_iter_calls = 0
fake_t3 = [300.0]
tc_proc = TelemetryCollector(psutil_fn=lambda: fp3, gpu_fn=lambda: None, monotonic_fn=lambda: fake_t3[0], proc_scan_interval=2.5)
tc_proc.sample_once()
for _ in range(3):
    fake_t3[0] += 1.0
    tc_proc.sample_once(process_spec="", read_gpu=False)
assert fp3.proc_iter_calls == 0
fake_t3[0] += 1.0
tc_proc.sample_once(process_spec="ffmpeg.exe", read_gpu=False)
fake_t3[0] += 1.0
tc_proc.sample_once(process_spec="ffmpeg.exe", read_gpu=False)
assert fp3.proc_iter_calls == 1
fake_t3[0] += 2.6
tc_proc.sample_once(process_spec="ffmpeg.exe", read_gpu=False)
assert fp3.proc_iter_calls == 2
print("   PASS: Exact process match & rate-limiting verified.")

# Test 38: Low-overhead IDLE + on-demand wake & >5s auto-pause
print("38. Testing IDLE low-overhead & on-demand >5s auto-pause:")
assert main.state.phase == SchedulerPhase.IDLE and main.telemetry.is_idle is True
ts_b = main.telemetry.get_snapshot(allow_lazy_sample=False).timestamp
time.sleep(1.2)
assert main.telemetry.get_snapshot(allow_lazy_sample=False).timestamp == ts_b
fake_t4 = [500.0]
fp4 = _FakePsutil({"Wi-Fi": SimpleNamespace(bytes_recv=100, bytes_sent=0)})
tc_lazy = TelemetryCollector(psutil_fn=lambda: fp4, gpu_fn=lambda: 12.0, monotonic_fn=lambda: fake_t4[0])
assert tc_lazy.is_paused is True
tc_lazy.get_live_sensor_view("cpu")
assert tc_lazy.is_paused is False
fake_t4[0] += 6.0
assert tc_lazy.is_paused is True
print("   PASS: Zero IDLE polling and >5s auto-pause verified.")

# Test 39: Strict HWND matcher (rejects normal browser tabs & IDEs)
print("39. Testing core.window.is_app_window() strict HWND matcher:")
assert is_app_window("Aether Sleep", "Chrome_WidgetWin_1", "chrome.exe") is True
assert is_app_window("29:45 · Aether Sleep", "Chrome_WidgetWin_1", "msedge.exe") is True
assert is_app_window("(10s) Hibernate · Aether Sleep", "Chrome_WidgetWin_1", "chrome.exe") is True
assert is_app_window("Monitoring · Aether Sleep", "Chrome_WidgetWin_1", "chrome.exe") is True
assert is_app_window("Aether Sleep - Google Chrome", "Chrome_WidgetWin_1", "chrome.exe") is False
assert is_app_window("Zealotch/Aether-Sleep - Google Chrome", "Chrome_WidgetWin_1", "chrome.exe") is False
assert is_app_window("Aether Sleep", "Chrome_WidgetWin_1", "code.exe") is False
print("   PASS: Strict HWND matcher accepts app-mode window and rejects browser tabs & IDEs.")

# Test 40: core.power Hibernate (shutdown /h), TimeoutExpired post-resume success, Shutdown, and Sleep
print("40. Testing core.power Hibernate, Shutdown, and Sleep:")
subproc_calls = []
orig_sub_run = _core_power.subprocess.run
orig_priv = _core_power._enable_shutdown_privilege
orig_hib_ok = _core_power.is_hibernate_allowed
orig_suspend = _core_power._powrprof.SetSuspendState
_core_power.subprocess.run = lambda cmd, **kw: (subproc_calls.append((cmd, kw)) or SimpleNamespace(returncode=0, stdout="", stderr=""))
_core_power.is_hibernate_allowed = lambda: True
assert _core_power.execute_os_action("hibernate") is True
assert subproc_calls[-1][0] == ["shutdown", "/h"] and subproc_calls[-1][1].get("creationflags") == _sp.CREATE_NO_WINDOW
assert _core_power.execute_os_action("shutdown") is True
assert subproc_calls[-1][0] == ["shutdown", "/s", "/t", "0"] and subproc_calls[-1][1].get("creationflags") == _sp.CREATE_NO_WINDOW
_core_power.subprocess.run = lambda cmd, **kw: (_ for _ in ()).throw(_sp.TimeoutExpired(cmd=cmd, timeout=5.0))
assert _core_power.execute_os_action("hibernate") is True
_core_power.subprocess.run = lambda cmd, **kw: SimpleNamespace(returncode=5, stdout="", stderr="Access is denied.")
assert _core_power.execute_os_action("hibernate") is False
priv_called = [0]
suspend_calls = []
_core_power._enable_shutdown_privilege = lambda: (priv_called.__setitem__(0, priv_called[0] + 1) or True)
_core_power._powrprof.SetSuspendState = lambda h, f, d: (suspend_calls.append((h, f, d)) or 1)
assert _core_power.execute_os_action("sleep") is True and priv_called[0] == 1 and suspend_calls == [(False, False, False)]
_core_power.subprocess.run = orig_sub_run
_core_power._enable_shutdown_privilege = orig_priv
_core_power.is_hibernate_allowed = orig_hib_ok
_core_power._powrprof.SetSuspendState = orig_suspend
print("   PASS: Hibernate/Shutdown/Sleep OS commands verified.")

# Test 41: Verify zero legacy shim endpoints remain on main module
print("41. Testing zero legacy compat shims remain on main:")
for removed_name in ("schedule", "cancel", "snooze", "get_current_state", "get_bootstrap_data", "get_autostart", "get_presets", "get_profiles", "get_setting", "save_setting", "check_existing_schedule", "get_system_caps"):
    assert not hasattr(main, removed_name), f"FAIL: Legacy shim still exists on main: {removed_name}"
print("   PASS: All legacy endpoints & shims cleanly removed from main.py.")

# Test 42: exitAfterAction=True + Hibernate/Sleep success -> closes app HWND & triggers shutdown
print("42. Testing exitAfterAction=True + Hibernate success & close_callback guard:")
assert ipc.get_bootstrap()["settings"]["exitAfterAction"] is False
assert ipc.update_settings({"exitAfterAction": True, "minimizeTray": False})["status"] == "success"
assert ipc.get_bootstrap()["settings"]["exitAfterAction"] is True
event_seq = []
shutdown_reqs = []
orig_close_win = main.close_app_window
orig_req_shutdown = main.request_shutdown
orig_exec_42 = main.execute_os_action
orig_hib_42 = main.is_hibernate_allowed
main.is_hibernate_allowed = lambda: True


def _mock_close_win_42():
    event_seq.append("close_hwnd")
    main.handle_window_close("index.html", [], delay_secs=0)
    return True


def _mock_exec_42(action):
    event_seq.append(f"exec:{action}")
    assert len(shutdown_reqs) == 0, "FAIL: close_callback prematurely triggered shutdown before execute_os_action"
    return True


main.close_app_window = _mock_close_win_42
main.execute_os_action = _mock_exec_42
main.request_shutdown = lambda: (event_seq.append("shutdown") or shutdown_reqs.append(1))
with main.state_lock:
    main.state.arm_timer(
        action="hibernate",
        target_time=datetime.now() + timedelta(seconds=1),
        total_duration=1,
        prevent_sleep=True,
        extra_config={"fade_out": False},
        grace_seconds=0,
        dry_run=False,
    )
time.sleep(2.2)
assert event_seq == ["close_hwnd", "exec:hibernate", "shutdown"], f"FAIL: Unexpected auto-exit sequence: {event_seq}"
assert main.state.phase == SchedulerPhase.IDLE and not main._suppress_close_shutdown.is_set()
main.close_app_window = orig_close_win
main.execute_os_action = orig_exec_42
main.request_shutdown = orig_req_shutdown
main.is_hibernate_allowed = orig_hib_42
print("   PASS: exitAfterAction closes HWND safely without close_callback race and exits after success.")

# Test 43: exitAfterAction=True + action_failed -> aborts auto-exit, stays alive, notifies error, returns to IDLE
print("43. Testing exitAfterAction=True + action_failed aborts auto-exit:")
fail_shutdowns = []
fail_notifs = []
fail_closes = []
orig_close_43 = main.close_app_window
orig_req_43 = main.request_shutdown
orig_exec_43 = main.execute_os_action
orig_notif_43 = main.show_notification
orig_hib_43 = main.is_hibernate_allowed
main.is_hibernate_allowed = lambda: True
main.close_app_window = lambda: (fail_closes.append(1) or True)
main.execute_os_action = lambda act: False
main.request_shutdown = lambda: fail_shutdowns.append(1)
main.show_notification = lambda title, msg: fail_notifs.append((title, msg))
with main.state_lock:
    main.state.arm_timer(
        action="sleep",
        target_time=datetime.now() + timedelta(seconds=1),
        total_duration=1,
        prevent_sleep=True,
        extra_config={"fade_out": False},
        grace_seconds=0,
        dry_run=False,
    )
time.sleep(2.2)
assert len(fail_shutdowns) == 0, "FAIL: Auto-exit must abort when action fails"
assert len(fail_notifs) >= 1, "FAIL: Error toast notification must be sent when action fails"
assert main.state.phase == SchedulerPhase.IDLE and main.state.last_abort_reason == "action_failed"
assert not main._suppress_close_shutdown.is_set()
# Also verify preflight failure does NOT close HWND
fail_closes.clear()
fail_notifs.clear()
main.is_hibernate_allowed = lambda: False
with main.state_lock:
    main.state.arm_timer(
        action="hibernate",
        target_time=datetime.now() + timedelta(seconds=1),
        total_duration=1,
        prevent_sleep=True,
        extra_config={"fade_out": False},
        grace_seconds=0,
        dry_run=False,
    )
time.sleep(2.2)
assert len(fail_closes) == 0 and len(fail_shutdowns) == 0 and len(fail_notifs) >= 1
assert main.state.phase == SchedulerPhase.IDLE and main.state.last_abort_reason == "action_failed"
main.close_app_window = orig_close_43
main.execute_os_action = orig_exec_43
main.request_shutdown = orig_req_43
main.show_notification = orig_notif_43
main.is_hibernate_allowed = orig_hib_43
print("   PASS: action_failed & preflight failure abort auto-exit, notify user, and return to IDLE.")

# Test 44: exitAfterAction=True + dry_run=True -> does NOT close HWND and does NOT exit
print("44. Testing exitAfterAction=True + dry_run=True guard:")
dry_closes = []
dry_shutdowns = []
dry_notifs = []
orig_close_44 = main.close_app_window
orig_req_44 = main.request_shutdown
orig_notif_44 = main.show_notification
main.close_app_window = lambda: (dry_closes.append(1) or True)
main.request_shutdown = lambda: dry_shutdowns.append(1)
main.show_notification = lambda title, msg: dry_notifs.append((title, msg))
with main.state_lock:
    main.state.arm_timer(
        action="hibernate",
        target_time=datetime.now() + timedelta(seconds=1),
        total_duration=1,
        prevent_sleep=True,
        extra_config={"fade_out": False},
        grace_seconds=0,
        dry_run=True,
    )
time.sleep(2.2)
assert len(dry_closes) == 0, "FAIL: Dry-run must NEVER close UI window"
assert len(dry_shutdowns) == 0, "FAIL: Dry-run must NEVER exit app"
assert any("DRY-RUN: Would exit Aether Sleep after hibernate" in m for _, m in dry_notifs), f"FAIL: Missing dry-run auto-exit notice: {dry_notifs}"
assert main.state.phase == SchedulerPhase.IDLE and main.state.last_abort_reason == "dry_run_completed"
main.close_app_window = orig_close_44
main.request_shutdown = orig_req_44
main.show_notification = orig_notif_44
print("   PASS: Dry-run guard skips window close and app exit while logging/notifying intent.")

# Test 45: exitAfterAction=True + Auto-Wake active -> closes HWND only, stays alive until wake completes
print("45. Testing exitAfterAction=True + Auto-Wake deferred exit:")
wake_closes = []
wake_shutdowns = []
wake_gate = threading.Event()
orig_close_45 = main.close_app_window
orig_req_45 = main.request_shutdown
orig_exec_45 = main.execute_os_action
orig_set_wake_45 = main.set_wake_timer
orig_close_wake_45 = main._close_wake_timer_unlocked
orig_wait_wake_45 = main.wait_for_wake_timer
orig_hib_45 = main.is_hibernate_allowed
main.is_hibernate_allowed = lambda: True
main.close_app_window = lambda: (wake_closes.append(1) or True)
main.execute_os_action = lambda act: True
main.request_shutdown = lambda: wake_shutdowns.append(1)
main.set_wake_timer = lambda dt: (setattr(main, "wake_timer_handle", 987654) or True)
main._close_wake_timer_unlocked = lambda: setattr(main, "wake_timer_handle", None)
main.wait_for_wake_timer = lambda handle, target_dt=None: wake_gate.wait(timeout=5.0)
with main.state_lock:
    main.state.arm_timer(
        action="hibernate",
        target_time=datetime.now() + timedelta(seconds=1),
        total_duration=1,
        prevent_sleep=True,
        extra_config={"wake_time": "07:00", "fade_out": False},
        grace_seconds=0,
        dry_run=False,
    )
time.sleep(2.2)
assert len(wake_closes) == 1, "FAIL: Expected HWND to close before suspend with Auto-Wake"
assert len(wake_shutdowns) == 0, "FAIL: Must NOT kill process before Auto-Wake completes"
assert main.wake_timer_handle == 987654, "FAIL: Wake timer handle must remain alive until wake completes"
# Simulate Eel close_callback while waiting for wake — must NOT exit!
main.handle_window_close("index.html", [], delay_secs=0)
assert len(wake_shutdowns) == 0, "FAIL: close_callback must not kill backend while Auto-Wake is pending"
# Now simulate wake completion
wake_gate.set()
time.sleep(0.6)
assert main.wake_timer_handle is None, "FAIL: Wake timer handle should be closed after wake completes"
assert len(wake_shutdowns) == 1, "FAIL: Should cleanly trigger auto-exit once wake completes"
main.close_app_window = orig_close_45
main.execute_os_action = orig_exec_45
main.request_shutdown = orig_req_45
main.set_wake_timer = orig_set_wake_45
main._close_wake_timer_unlocked = orig_close_wake_45
main.wait_for_wake_timer = orig_wait_wake_45
main.is_hibernate_allowed = orig_hib_45
ipc.update_settings({"exitAfterAction": False, "minimizeTray": True})
print("   PASS: Auto-Wake keeps backend alive until wake completes, then exits cleanly.")

# Test 46: Graceful shutdown exits background thread cleanly & cleanup_resources succeeds
print("46. Testing graceful shutdown via request_shutdown():")
main.request_shutdown()
bg_thread.join(timeout=3.0)
assert not bg_thread.is_alive(), "FAIL: background_timer_loop did not exit after request_shutdown()"
main.cleanup_resources()
print("   PASS: background_timer_loop exited cleanly and cleanup_resources completed.")

shutil.rmtree(_test_tmp_dir, ignore_errors=True)
print("\n=== ALL 46 LEAN-IPC TESTS PASSED! ===")
sys.exit(0)
