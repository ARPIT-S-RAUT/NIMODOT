"""NIMODOT application entrypoint — Full-Stack Python Edition."""
from __future__ import annotations

import atexit
import ctypes
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from .api.server import LocalApiServer
from .core.database import Database, get_data_dir
from .core.events import AppEventBus
from .services import win32
from .services.discord_svc import DiscordService
from .services.media import MediaService
from .services.monitor import SystemMonitorService
from .services.taskbar import TaskbarService
from .services.updater import UpdateChecker
from .services.wallpaper import LiveWallpaperWindow
from .ui.dock import DockWindow
from .ui.island import IslandWindow
from .ui.settings_window import SettingsWindow
from .ui.tray import NimodotTray
from .ui.widgets import DesktopWidgetWindow


def _log_error(exc_type, exc_val, exc_tb) -> None:
    try:
        win32.restore_native_taskbar()
        log_file = get_data_dir() / "error.log"
        with open(log_file, "a", encoding="utf-8") as f:
            f.write("".join(traceback.format_exception(exc_type, exc_val, exc_tb)) + "\n")
    except Exception:
        pass


class SingleInstanceLock:
    def __init__(self, name: str = "Local\\NIMODOT_Python_SingleInstance") -> None:
        self._handle = ctypes.windll.kernel32.CreateMutexW(None, False, name)
        self.already_running = ctypes.windll.kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS

    def release(self) -> None:
        if self._handle:
            ctypes.windll.kernel32.CloseHandle(self._handle)
            self._handle = None


def main() -> int:
    sys.excepthook = _log_error
    atexit.register(win32.restore_native_taskbar)

    lock = SingleInstanceLock()
    if lock.already_running:
        return 0

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("NIMODOT")

    db = Database()
    settings = db.load_settings()
    bus = AppEventBus()
    taskbar = TaskbarService()

    # Forward service callbacks safely into Qt signals
    monitor = SystemMonitorService(on_update=lambda snap: bus.telemetry_updated.emit(snap))
    media = MediaService(on_update=lambda state: bus.media_updated.emit(state))
    discord = DiscordService(mute_hotkey=settings.discord_mute_hotkey, deafen_hotkey=settings.discord_deafen_hotkey)
    updater = UpdateChecker(auto_check=settings.check_updates_automatically)
    wallpaper = LiveWallpaperWindow()
    wallpaper.configure(settings.live_wallpaper_enabled, settings.live_wallpaper_path, settings.live_wallpaper_muted)

    # FastAPI local REST + WebSocket backend
    api = LocalApiServer(db=db, bus=bus, monitor=monitor, media=media, port=settings.api_port)
    if settings.api_enabled:
        api.start()

    # Desktop Windows
    island = IslandWindow(db=db, monitor=monitor, media=media, discord=discord)
    dock = DockWindow(db=db, taskbar=taskbar, monitor=monitor)
    hub = SettingsWindow(db=db, taskbar=taskbar, api_url=api.url, monitor=monitor, media=media)
    tray = NimodotTray(api_docs_url=api.docs_url)

    widgets: list[DesktopWidgetWindow] = []

    def build_widgets() -> None:
        for w in widgets:
            w.close()
            w.deleteLater()
        widgets.clear()
        for cfg in db.get_widgets():
            win = DesktopWidgetWindow(config=cfg, db=db, media=media)
            win.open_settings_requested.connect(show_hub)
            win.update_telemetry(monitor.latest)
            win.update_media(media.latest)
            widgets.append(win)

    def apply_all_settings(s) -> None:
        island.apply_settings(s)
        dock.apply_settings(s)
        for w in widgets:
            w.apply_settings(s)
        discord.reconfigure(s.discord_mute_hotkey, s.discord_deafen_hotkey)
        wallpaper.configure(s.live_wallpaper_enabled, s.live_wallpaper_path, s.live_wallpaper_muted)
        api.broadcast({"type": "settings", "data": s.model_dump()})

    def show_hub() -> None:
        hub.load_from_db()
        hub.show()
        hub.raise_()
        hub.activateWindow()

    # Record periodic telemetry history to SQLite & stream via WebSocket
    _tick_counter = {"n": 0}

    def on_telemetry(snap) -> None:
        island.update_telemetry(snap)
        dock.update_telemetry(snap)
        wallpaper.set_fullscreen_pause(snap.fullscreen_app, db.load_settings().live_wallpaper_pause_fullscreen)
        for w in widgets:
            w.update_telemetry(snap)
        api.broadcast({"type": "telemetry", "data": snap.model_dump()})
        _tick_counter["n"] += 1
        if _tick_counter["n"] % 5 == 0:
            db.record_telemetry(snap)

    def on_media(m) -> None:
        island.update_media(m)
        for w in widgets:
            w.update_media(m)
        api.broadcast({"type": "media", "data": m.model_dump()})

    def shutdown() -> None:
        monitor.stop()
        media.stop()
        discord.stop()
        updater.stop()
        wallpaper.stop_wallpaper()
        api.stop()
        taskbar.shutdown()
        db.close()
        lock.release()
        tray.hide()
        app.quit()

    def on_update_available(info) -> None:
        hub.show_update_available(info)
        island.show_toast(f"Update v{info.version} ready!")
        tray.showMessage(
            f"NIMODOT v{info.version} Available!",
            "Open Settings → API & Updates to download the latest release.",
            tray.MessageIcon.NoIcon,
            4500,
        )

    # Wire Signals
    bus.settings_changed.connect(apply_all_settings)
    discord.state_changed.connect(island.update_discord)
    updater.update_available.connect(on_update_available)
    updater.up_to_date.connect(hub.show_up_to_date)
    hub.check_updates_requested.connect(updater.check_async)
    bus.telemetry_updated.connect(on_telemetry)
    bus.media_updated.connect(on_media)
    bus.shelf_changed.connect(island.refresh_shelf)
    bus.widgets_changed.connect(build_widgets)
    bus.pinned_apps_changed.connect(dock.rebuild_pinned)
    bus.ws_clients_changed.connect(hub.set_ws_clients)
    bus.pet_triggered.connect(lambda msg: island.show_toast(msg))
    bus.open_settings_requested.connect(show_hub)
    bus.quit_requested.connect(shutdown)

    island.open_settings_requested.connect(show_hub)
    island.settings_changed.connect(lambda s: bus.settings_changed.emit(s))
    dock.open_settings_requested.connect(show_hub)
    dock.settings_changed.connect(lambda s: bus.settings_changed.emit(s))
    dock.exit_requested.connect(shutdown)
    hub.settings_updated.connect(lambda s: bus.settings_changed.emit(s))
    hub.widgets_updated.connect(build_widgets)
    hub.pinned_apps_updated.connect(dock.rebuild_pinned)
    hub.exit_requested.connect(shutdown)

    tray.open_settings.connect(show_hub)
    tray.toggle_island.connect(lambda: _flip_setting(db, bus, "island_enabled"))
    tray.toggle_fps_hud.connect(lambda: _flip_setting(db, bus, "gaming_fps_overlay"))
    tray.toggle_widgets.connect(lambda: _flip_setting(db, bus, "widgets_enabled"))
    tray.toggle_dock.connect(lambda: _flip_setting(db, bus, "dock_enabled"))
    tray.toggle_sleep.connect(lambda: _flip_sleep(db, bus, island))
    tray.restore_taskbar.connect(lambda: _restore_tb(db, bus, taskbar))
    tray.exit_app.connect(shutdown)

    # Show UI
    build_widgets()
    island.show()
    dock.show()
    tray.show()

    # Push initial snapshots
    on_telemetry(monitor.latest)
    on_media(media.latest)

    if not settings.first_run_completed:
        settings.first_run_completed = True
        db.save_settings(settings)
        tray.showMessage(
            "NIMODOT v0.2 is live ✨",
            f"Hover the top pill for Nimo's hub, or explore the local API at {api.docs_url}",
            tray.MessageIcon.NoIcon,
            3200,
        )
        QTimer.singleShot(250, show_hub)

    return app.exec()


def _flip_setting(db: Database, bus: AppEventBus, field: str) -> None:
    s = db.load_settings()
    setattr(s, field, not getattr(s, field))
    db.save_settings(s)
    bus.settings_changed.emit(s)


def _flip_sleep(db: Database, bus: AppEventBus, island: IslandWindow) -> None:
    s = db.load_settings()
    s.companion_sleeping = not s.companion_sleeping
    db.save_settings(s)
    bus.settings_changed.emit(s)
    island.show_toast("zzZ… goodnight!" if s.companion_sleeping else "Nimo is awake! ✨")


def _restore_tb(db: Database, bus: AppEventBus, taskbar: TaskbarService) -> None:
    s = db.load_settings()
    s.hide_native_taskbar = False
    taskbar.restore_native()
    db.save_settings(s)
    bus.settings_changed.emit(s)
