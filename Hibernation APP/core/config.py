"""Configuration, paths, constants, atomic JSON I/O, and rotating logging."""

import json
import logging
import os
import sys
import tempfile
from logging.handlers import RotatingFileHandler

APP_VERSION = "2.0.0"
GITHUB_REPO = "Zealotch/Aether-Sleep"

VALID_ACTIONS = ("hibernate", "sleep", "shutdown", "lock", "display_off")
VALID_MODES = ("timer", "smart")
VALID_SMART_TYPES = ("network", "cpu", "gpu", "battery", "process", "combined")

ACTION_LABELS = {
    "hibernate": "Hibernate",
    "sleep": "Sleep",
    "shutdown": "Shutdown",
    "lock": "Lock Screen",
    "display_off": "Turn Off Display",
}

AUTOSTART_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE_NAME = "AetherSleep"

IGNORED_SYSTEM_PROCS = {
    "system", "system idle process", "registry", "memory compression",
    "svchost.exe", "csrss.exe", "wininit.exe", "services.exe", "lsass.exe",
    "smss.exe", "fontdrvhost.exe", "dwm.exe", "conhost.exe", "sihost.exe",
    "taskhostw.exe", "ctfmon.exe", "runtimebroker.exe", "dllhost.exe",
    "wmiprvse.exe", "searchindexer.exe", "spoolsv.exe", "audiodg.exe",
    "msmpeng.exe", "nissrv.exe", "securityhealthservice.exe", "dashost.exe",
    "backgroundtaskhost.exe", "applicationframehost.exe", "textinputhost.exe",
    "shellexperiencehost.exe", "startmenuexperiencehost.exe", "searchhost.exe",
    "widgets.exe", "widgetservice.exe", "lockapp.exe", "explorer.exe",
    "aethersleep.exe", "aether sleep.exe", "systemsettings.exe", "smartscreen.exe",
    "securityhealthsystray.exe", "msedgewebview2.exe", "phoneexperiencehost.exe",
}


def get_resource_dir():
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def get_data_dir():
    appdata = os.environ.get("APPDATA")
    if appdata:
        return os.path.join(appdata, "AetherSleep")
    return os.path.join(os.path.expanduser("~"), ".aethersleep")


def _setup_logger():
    log = logging.getLogger("AetherSleep")
    if log.handlers:
        return log
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    try:
        data_dir = get_data_dir()
        os.makedirs(data_dir, exist_ok=True)
        fh = RotatingFileHandler(
            os.path.join(data_dir, "app.log"),
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        fh.setFormatter(fmt)
        log.addHandler(fh)
    except Exception:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        log.addHandler(sh)
    return log


logger = _setup_logger()


def install_exception_hooks():
    """Forward all unhandled main-thread and worker-thread exceptions to app.log."""
    def _flush():
        for h in logger.handlers:
            try:
                h.flush()
            except Exception:
                pass

    def _sys_hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        logger.critical("Unhandled exception", exc_info=(exc_type, exc_value, exc_tb))
        _flush()

    def _thread_hook(args):
        tname = args.thread.name if getattr(args, "thread", None) else "unknown"
        logger.critical(
            "Unhandled exception in thread %s",
            tname,
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )
        _flush()

    sys.excepthook = _sys_hook
    if hasattr(sys.modules.get("threading") or __import__("threading"), "excepthook"):
        __import__("threading").excepthook = _thread_hook


def atomic_write_json(path, payload):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=parent or ".")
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
