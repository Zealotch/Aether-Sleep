"""System tray icon and dynamic multi-language quick action menu controller."""

import os
import threading

from core.config import get_resource_dir, logger
from core.i18n import action_label, tr

MAX_TRAY_TITLE_LEN = 120


class TrayController:
    """Manages the pystray icon, Win32-safe hover title, and localized menu callbacks."""

    def __init__(self, on_show, on_quick_start, on_snooze, on_cancel, on_exit, get_lang=None):
        self._on_show = on_show
        self._on_quick_start = on_quick_start
        self._on_snooze = on_snooze
        self._on_cancel = on_cancel
        self._on_exit = on_exit
        self._get_lang = get_lang or (lambda: "en")
        self.icon = None
        self._pystray = None

    def _build_menu(self, pystray_mod):
        lang = self._get_lang() or "en"
        qs_lbl = lambda act, mins: tr(lang, "tray_qs_item", action=action_label(lang, act), mins=mins)
        quick_menu = pystray_mod.Menu(
            pystray_mod.MenuItem(qs_lbl("hibernate", 30), lambda i, it: self._on_quick_start(30, "hibernate")),
            pystray_mod.MenuItem(qs_lbl("hibernate", 60), lambda i, it: self._on_quick_start(60, "hibernate")),
            pystray_mod.MenuItem(qs_lbl("sleep", 30), lambda i, it: self._on_quick_start(30, "sleep")),
            pystray_mod.MenuItem(qs_lbl("sleep", 60), lambda i, it: self._on_quick_start(60, "sleep")),
            pystray_mod.MenuItem(qs_lbl("lock", 15), lambda i, it: self._on_quick_start(15, "lock")),
        )
        return pystray_mod.Menu(
            pystray_mod.MenuItem(tr(lang, "tray_open"), lambda i, it: self._on_show(), default=True),
            pystray_mod.MenuItem(tr(lang, "tray_quick_start"), quick_menu),
            pystray_mod.MenuItem(tr(lang, "tray_snooze"), lambda i, it: self._on_snooze()),
            pystray_mod.MenuItem(tr(lang, "tray_cancel"), lambda i, it: self._on_cancel()),
            pystray_mod.MenuItem(tr(lang, "tray_exit"), self._handle_exit),
        )

    def start(self):
        def _run():
            try:
                from PIL import Image
                import pystray

                self._pystray = pystray
                icon_path = os.path.join(get_resource_dir(), "icon.ico")
                icon_img = Image.open(icon_path)
                menu = self._build_menu(pystray)
                self.icon = pystray.Icon("AetherSleep", icon_img, "Aether Sleep", menu)
                self.icon.run()
            except Exception as e:
                logger.warning("Tray icon failed: %s", e)

        threading.Thread(target=_run, daemon=True).start()

    def refresh_menu(self):
        if self.icon is not None and self._pystray is not None:
            try:
                self.icon.menu = self._build_menu(self._pystray)
                self.icon.update_menu()
            except Exception as e:
                logger.debug("Tray refresh_menu failed: %s", e)

    def _handle_exit(self, icon=None, item=None):
        self.stop()
        self._on_exit()

    def set_title(self, title):
        safe = str(title or "Aether Sleep")
        if len(safe) > MAX_TRAY_TITLE_LEN:
            safe = safe[: MAX_TRAY_TITLE_LEN - 3] + "..."
        if self.icon is not None and self.icon.title != safe:
            try:
                self.icon.title = safe
            except Exception as e:
                logger.debug("Tray set_title failed: %s", e)
        return safe

    def stop(self):
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:
                pass
