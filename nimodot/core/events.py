"""Central Qt signal bus + thread-safe subscriber hook for the FastAPI WebSocket bridge."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from .models import AppSettings, MediaState, SystemTelemetry


class AppEventBus(QObject):
    settings_changed = Signal(object)       # AppSettings
    telemetry_updated = Signal(object)      # SystemTelemetry
    media_updated = Signal(object)          # MediaState
    shelf_changed = Signal()
    widgets_changed = Signal()
    pinned_apps_changed = Signal()
    pet_triggered = Signal(str)             # toast message
    ws_clients_changed = Signal(int)        # count of connected WebSocket clients
    open_settings_requested = Signal()
    quit_requested = Signal()
    toast_requested = Signal(str)
