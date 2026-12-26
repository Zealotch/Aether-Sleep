"""Win32 window management, toast notifications, and single-instance IPC."""

import ctypes
from ctypes import wintypes
import os
import re
import threading

from core.config import get_data_dir, get_resource_dir, logger


def show_notification(title, message, data_dir_fn=None):
    resolve_data = data_dir_fn or get_data_dir

    def _dispatch():
        try:
            from winotify import Notification, audio

            res_dir = get_resource_dir()
            bundled_png = os.path.join(res_dir, "icon.png")
            if os.path.exists(bundled_png):
                icon_path = bundled_png
            else:
                icon_ico = os.path.join(res_dir, "icon.ico")
                data_dir = resolve_data()
                icon_png = os.path.join(data_dir, "icon.png")
                if not os.path.exists(icon_png) and os.path.exists(icon_ico):
                    try:
                        from PIL import Image

                        os.makedirs(data_dir, exist_ok=True)
                        Image.open(icon_ico).save(icon_png, "PNG")
                    except Exception:
                        pass
                icon_path = icon_png if os.path.exists(icon_png) else icon_ico

            toast = Notification(app_id="Aether Sleep", title=title, msg=message, icon=icon_path)
            toast.set_audio(audio.Default, loop=False)
            toast.show()
        except Exception as e:
            logger.debug("Notification error: %s", e)

    threading.Thread(target=_dispatch, daemon=True).start()


APP_WINDOW_CLASS = "Chrome_WidgetWin_1"
APP_BROWSER_EXES = frozenset({"chrome.exe", "msedge.exe", "brave.exe", "vivaldi.exe", "opera.exe"})
EXACT_APP_TITLE = "Aether Sleep"
_BROWSER_TAB_SUFFIXES = (
    " - Google Chrome",
    " - Microsoft Edge",
    " - Microsoft\u200b Edge",
    " - Brave",
    " - Vivaldi",
    " - Opera",
)
_APP_DYNAMIC_TITLE_PATTERNS = (
    re.compile(r"^.+ · Aether Sleep$"),
)


def is_app_window(title, class_name, exe_name):
    """Strict HWND matcher: app-mode title + Chrome_WidgetWin_1 + browser exe (rejects normal tabs)."""
    if str(class_name or "") != APP_WINDOW_CLASS:
        return False
    if str(exe_name or "").strip().lower() not in APP_BROWSER_EXES:
        return False
    clean_title = str(title or "").strip()
    if not clean_title:
        return False
    if any(clean_title.endswith(sfx) for sfx in _BROWSER_TAB_SUFFIXES):
        return False
    if clean_title == EXACT_APP_TITLE:
        return True
    return any(pat.match(clean_title) for pat in _APP_DYNAMIC_TITLE_PATTERNS)


def _get_process_exe_name(pid):
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    except Exception:
        return ""
    finally:
        kernel32.CloseHandle(handle)


def get_hwnd():
    user32 = ctypes.windll.user32
    found = [None]

    def enum_cb(h, _):
        if not user32.IsWindowVisible(h):
            return True
        cls_buf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(h, cls_buf, len(cls_buf))
        if cls_buf.value != APP_WINDOW_CLASS:
            return True
        length = user32.GetWindowTextLengthW(h)
        if length <= 0:
            return True
        title_buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(h, title_buf, length + 1)
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        exe_name = _get_process_exe_name(pid.value) if pid.value else ""
        if is_app_window(title_buf.value, cls_buf.value, exe_name):
            found[0] = h
            return False
        return True

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
    return found[0]


def show_window(eel_mod):
    try:
        hwnd = get_hwnd()
        if hwnd and len(eel_mod._websockets) > 0:
            user32 = ctypes.windll.user32
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)
            else:
                user32.ShowWindow(hwnd, 5)
            user32.SetForegroundWindow(hwnd)
        else:
            eel_mod.show("index.html")
    except Exception as e:
        logger.warning("Failed to start/restore window: %s", e)


def set_topmost(topmost):
    try:
        hwnd = get_hwnd()
        if not hwnd:
            return
        HWND_TOPMOST = wintypes.HWND(-1)
        HWND_NOTOPMOST = wintypes.HWND(-2)
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        insert_after = HWND_TOPMOST if topmost else HWND_NOTOPMOST
        ctypes.windll.user32.SetWindowPos(
            wintypes.HWND(hwnd),
            insert_after,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE,
        )
    except Exception as e:
        logger.warning("Error setting topmost: %s", e)


def minimize_window():
    hwnd = get_hwnd()
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 6)


WM_CLOSE = 0x0010


def close_app_window():
    """Send WM_CLOSE strictly to Aether Sleep's own app-mode HWND (never normal browser tabs)."""
    try:
        hwnd = get_hwnd()
        if not hwnd:
            return False
        ok = bool(ctypes.windll.user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0))
        if not ok:
            logger.warning("PostMessageW(WM_CLOSE) failed for HWND %s", hwnd)
        return ok
    except Exception as e:
        logger.warning("Failed closing app window: %s", e)
        return False


class _FLASHWINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("hwnd", wintypes.HWND),
        ("dwFlags", wintypes.DWORD),
        ("uCount", wintypes.UINT),
        ("dwTimeout", wintypes.DWORD),
    ]


def flash_window(count=5):
    """Flash the window & taskbar button to grab attention even over fullscreen apps."""
    try:
        hwnd = get_hwnd()
        if not hwnd:
            return
        FLASHW_ALL = 0x00000003
        FLASHW_TIMERNOFG = 0x0000000C
        info = _FLASHWINFO(
            ctypes.sizeof(_FLASHWINFO),
            wintypes.HWND(hwnd),
            FLASHW_ALL | FLASHW_TIMERNOFG,
            int(count),
            0,
        )
        ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))
    except Exception as e:
        logger.debug("FlashWindowEx failed: %s", e)


class SingleInstanceManager:
    """Enforces single application instance and focuses existing window on second launch."""

    MUTEX_NAME = "Global\\AetherSleep_Mutex_v1"
    SHOW_EVENT_NAMES = ("Global\\AetherSleep_ShowEvent_v1", "Local\\AetherSleep_ShowEvent_v1")

    def __init__(self, shutdown_event, on_show_callback):
        self._shutdown_event = shutdown_event
        self._on_show_callback = on_show_callback
        self.mutex_handle = None
        self.show_event_handle = None

    def acquire_or_signal_existing(self):
        kernel32 = ctypes.windll.kernel32
        self.mutex_handle = kernel32.CreateMutexW(None, False, self.MUTEX_NAME)
        if kernel32.GetLastError() == 183:
            EVENT_MODIFY_STATE = 0x0002
            signaled = False
            for ev_name in self.SHOW_EVENT_NAMES:
                ev = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, ev_name)
                if ev:
                    kernel32.SetEvent(ev)
                    kernel32.CloseHandle(ev)
                    signaled = True
                    break
            if not signaled:
                hwnd = get_hwnd()
                if hwnd:
                    user32 = ctypes.windll.user32
                    user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)
                    user32.SetForegroundWindow(hwnd)
            return False

        for ev_name in self.SHOW_EVENT_NAMES:
            ev = kernel32.CreateEventW(None, False, False, ev_name)
            if ev and kernel32.GetLastError() != 5:
                self.show_event_handle = ev
                break
        return True

    def start_listener(self):
        if not self.show_event_handle:
            return
        kernel32 = ctypes.windll.kernel32

        def _listener():
            while not self._shutdown_event.is_set():
                res = kernel32.WaitForSingleObject(self.show_event_handle, 500)
                if self._shutdown_event.is_set():
                    break
                if res == 0:
                    self._on_show_callback()

        threading.Thread(target=_listener, daemon=True).start()

    def signal_event(self):
        if self.show_event_handle:
            try:
                ctypes.windll.kernel32.SetEvent(self.show_event_handle)
            except Exception:
                pass

    def close(self):
        kernel32 = ctypes.windll.kernel32
        if self.show_event_handle:
            try:
                kernel32.CloseHandle(self.show_event_handle)
            except Exception:
                pass
            self.show_event_handle = None
        if self.mutex_handle:
            try:
                kernel32.CloseHandle(self.mutex_handle)
            except Exception:
                pass
            self.mutex_handle = None
