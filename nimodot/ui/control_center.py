"""OLED Liquid Glass Quick Control Center popup for Wi-Fi, Bluetooth, Brightness, Volume & Power."""
from __future__ import annotations

import threading

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..core.database import Database
from ..core.models import AppSettings, SystemTelemetry
from ..services import win32
from ..services.monitor import SystemMonitorService
from .controls import VectorIconButton, draw_vector_icon
from .glass import LiquidGlassPanel, build_pill_stylesheet


class QuickTileButton(QPushButton):
    """Clean OLED rounded quick-toggle tile with vector icon, title & live status caption."""

    def __init__(self, icon_name: str, title: str, subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._title = title
        self._subtitle = subtitle
        self._active = False
        self._hovered = False
        self.setFixedHeight(58)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("border: none; background: transparent; padding: 0;")

    def set_state(self, active: bool, subtitle: str | None = None) -> None:
        self._active = active
        if subtitle is not None:
            self._subtitle = subtitle
        self.update()

    def enterEvent(self, e) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

        if self._active:
            bg = QColor("#F2F4F8")
            fg = QColor("#0B0D12")
            sub_fg = QColor("#4B5563")
            bd = QColor(255, 255, 255, 190)
        else:
            bg = QColor(255, 255, 255, 26 if self._hovered else 14)
            fg = QColor("#F3F4F6")
            sub_fg = QColor("#8A93A5")
            bd = QColor(255, 255, 255, 38 if self._hovered else 20)

        p.setBrush(bg)
        p.setPen(QPen(bd, 1.0))
        p.drawRoundedRect(r, 14, 14)

        draw_vector_icon(p, self._icon_name, QRectF(r.left() + 10, r.top() + 11, 16, 16), fg, stroke=1.65)

        p.setPen(fg)
        p.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.DemiBold))
        p.drawText(QRectF(r.left() + 10, r.top() + 30, r.width() - 16, 13), Qt.AlignmentFlag.AlignVCenter, self._title)

        if self._subtitle:
            p.setPen(sub_fg)
            p.setFont(QFont("Segoe UI Variable Text", 7))
            p.drawText(QRectF(r.left() + 10, r.top() + 42, r.width() - 16, 12), Qt.AlignmentFlag.AlignVCenter, self._subtitle[:15])


class ControlCenterWindow(QWidget):
    """Floating Quick Settings / Control Center anchored cleanly above the Dock."""

    settings_changed = Signal(object)
    open_settings_requested = Signal()
    toggle_taskbar_requested = Signal()

    def __init__(self, db: Database, monitor: SystemMonitorService) -> None:
        super().__init__(None)
        self.db = db
        self.monitor = monitor
        self._settings = db.load_settings()
        self._wifi_on = False
        self._wifi_ssid = "Wi-Fi"
        self._bt_on = False
        self._brightness = 80
        self._last_vol = monitor.latest.volume_percent
        self._updating_sliders = False

        self.setWindowTitle("NIMODOT Control Center")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.Popup
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(336, 330)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.glass = LiquidGlassPanel(
            self,
            radius=22.0,
            opacity=0.95,
            theme_id=self._settings.theme,
            enable_sheen=self._settings.enable_cursor_sheen,
            enable_specular=True,
            pure_oled=(self._settings.theme == "obsidian"),
        )
        outer.addWidget(self.glass)

        lay = QVBoxLayout(self.glass)
        lay.setContentsMargins(14, 14, 14, 12)
        lay.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        title = QLabel("Control Center")
        title.setFont(QFont("Segoe UI Variable Display", 11, QFont.Weight.Bold))
        hdr.addWidget(title)
        hdr.addStretch(1)
        self.lbl_status = QLabel("100% · 144Hz")
        self.lbl_status.setProperty("role", "muted")
        self.lbl_status.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.DemiBold))
        hdr.addWidget(self.lbl_status)
        lay.addLayout(hdr)

        # 3x2 Connectivity & Mode Tiles
        grid = QGridLayout()
        grid.setSpacing(8)

        self.t_wifi = QuickTileButton("wifi", "Wi-Fi", "Checking…")
        self.t_wifi.clicked.connect(lambda: self._open_uri("ms-settings:network-wifi"))
        grid.addWidget(self.t_wifi, 0, 0)

        self.t_bt = QuickTileButton("bluetooth", "Bluetooth", "Ready")
        self.t_bt.clicked.connect(lambda: self._open_uri("ms-settings:bluetooth"))
        grid.addWidget(self.t_bt, 0, 1)

        self.t_air = QuickTileButton("airplane", "Airplane", "Off")
        self.t_air.clicked.connect(lambda: self._open_uri("ms-settings:network-airplanemode"))
        grid.addWidget(self.t_air, 0, 2)

        self.t_night = QuickTileButton("sun", "Night Light", "Display")
        self.t_night.clicked.connect(lambda: self._open_uri("ms-settings:nightlight"))
        grid.addWidget(self.t_night, 1, 0)

        self.t_game = QuickTileButton("fps", "FPS HUD", "Off")
        self.t_game.clicked.connect(self._toggle_fps_hud)
        grid.addWidget(self.t_game, 1, 1)

        self.t_quiet = QuickTileButton("moon", "Nimo Sleep", "Awake")
        self.t_quiet.clicked.connect(self._toggle_sleep)
        grid.addWidget(self.t_quiet, 1, 2)

        lay.addLayout(grid)

        # Brightness slider card
        b_card = QFrame()
        b_card.setObjectName("SliderCardB")
        b_card.setStyleSheet("QFrame#SliderCardB { background: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,16); border-radius: 14px; }")
        bl = QHBoxLayout(b_card)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(10)
        b_ico = VectorIconButton("sun", size=22, icon_size=14, color="#E5E7EB")
        bl.addWidget(b_ico)
        self.sl_bright = QSlider(Qt.Orientation.Horizontal)
        self.sl_bright.setRange(10, 100)
        self.sl_bright.setValue(80)
        self.sl_bright.valueChanged.connect(self._on_brightness_changed)
        bl.addWidget(self.sl_bright, 1)
        self.lbl_bright = QLabel("80%")
        self.lbl_bright.setFixedWidth(32)
        self.lbl_bright.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_bright.setProperty("role", "muted")
        self.lbl_bright.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.DemiBold))
        bl.addWidget(self.lbl_bright)
        lay.addWidget(b_card)

        # Volume slider card
        v_card = QFrame()
        v_card.setObjectName("SliderCardV")
        v_card.setStyleSheet("QFrame#SliderCardV { background: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,16); border-radius: 14px; }")
        vl = QHBoxLayout(v_card)
        vl.setContentsMargins(12, 8, 12, 8)
        vl.setSpacing(10)
        self.v_ico = VectorIconButton("volume", size=22, icon_size=14, color="#E5E7EB")
        self.v_ico.setToolTip("Mute / Unmute")
        self.v_ico.clicked.connect(self.monitor.toggle_mute)
        vl.addWidget(self.v_ico)
        self.sl_vol = QSlider(Qt.Orientation.Horizontal)
        self.sl_vol.setRange(0, 100)
        self.sl_vol.setValue(self._last_vol)
        self.sl_vol.valueChanged.connect(self._on_volume_changed)
        vl.addWidget(self.sl_vol, 1)
        self.lbl_vol = QLabel(f"{self._last_vol}%")
        self.lbl_vol.setFixedWidth(32)
        self.lbl_vol.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_vol.setProperty("role", "muted")
        self.lbl_vol.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.DemiBold))
        vl.addWidget(self.lbl_vol)
        lay.addWidget(v_card)

        # Bottom quick system actions
        foot = QHBoxLayout()
        foot.setSpacing(6)

        btn_win_qs = QPushButton("Win Quick")
        btn_win_qs.setToolTip("Open native Windows 11 Quick Settings (Win+A)")
        btn_win_qs.setStyleSheet("padding: 6px 10px; font-size: 10px; border-radius: 10px;")
        btn_win_qs.clicked.connect(self._open_native_qs)
        foot.addWidget(btn_win_qs)

        self.btn_tb = QPushButton("Taskbar")
        self.btn_tb.setToolTip("Show / hide native Windows taskbar")
        self.btn_tb.setStyleSheet("padding: 6px 10px; font-size: 10px; border-radius: 10px;")
        self.btn_tb.clicked.connect(self._on_toggle_taskbar)
        foot.addWidget(self.btn_tb)

        foot.addStretch(1)

        b_tm = VectorIconButton("taskmgr", size=28, icon_size=14, color="#D5DAE3", fill_bg="rgba(255,255,255,14)", radius=10)
        b_tm.setToolTip("Task Manager")
        b_tm.clicked.connect(lambda: (self.hide(), win32.open_task_manager()))
        foot.addWidget(b_tm)

        b_lock = VectorIconButton("lock", size=28, icon_size=13, color="#D5DAE3", fill_bg="rgba(255,255,255,14)", radius=10)
        b_lock.setToolTip("Lock PC")
        b_lock.clicked.connect(lambda: (self.hide(), win32.lock_workstation()))
        foot.addWidget(b_lock)

        b_cfg = VectorIconButton("settings", size=28, icon_size=14, color="#D5DAE3", fill_bg="rgba(255,255,255,14)", radius=10)
        b_cfg.setToolTip("NIMODOT Settings")
        b_cfg.clicked.connect(lambda: (self.hide(), self.open_settings_requested.emit()))
        foot.addWidget(b_cfg)

        lay.addLayout(foot)
        self.apply_settings(self._settings)

    def apply_settings(self, s: AppSettings) -> None:
        self._settings = s
        self.setStyleSheet(build_pill_stylesheet(s.theme))
        self.glass.apply_style(theme_id=s.theme, opacity=0.95, pure_oled=(s.theme == "obsidian"))
        self.t_game.set_state(s.gaming_fps_overlay, "Pinned" if s.gaming_fps_overlay else "Off")
        self.t_quiet.set_state(s.companion_sleeping, "Sleeping" if s.companion_sleeping else "Awake")
        self.btn_tb.setText("Show Bar" if s.hide_native_taskbar else "Hide Bar")

    def update_telemetry(self, snap: SystemTelemetry) -> None:
        bat = f"{snap.battery_percent}% · " if snap.has_battery else ""
        self.lbl_status.setText(f"{bat}{snap.refresh_hz}Hz · CPU {snap.cpu_percent:.0f}%")
        self.v_ico.set_icon("mute" if snap.is_muted else "volume")
        self._updating_sliders = True
        self.sl_vol.setValue(snap.volume_percent)
        self.lbl_vol.setText("Off" if snap.is_muted else f"{snap.volume_percent}%")
        self._last_vol = snap.volume_percent
        self._updating_sliders = False

    def refresh_hardware_async(self) -> None:
        """Polls Wi-Fi, Bluetooth, and Brightness in the background so popup opens instantaneously."""
        def worker() -> None:
            wifi_on, ssid = win32.get_wifi_status()
            bt_on = win32.get_bluetooth_enabled()
            br = win32.get_brightness()
            QTimer.singleShot(0, lambda: self._apply_hardware(wifi_on, ssid, bt_on, br))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_hardware(self, wifi_on: bool, ssid: str, bt_on: bool, br: int | None) -> None:
        self._wifi_on = wifi_on
        self._wifi_ssid = ssid
        self._bt_on = bt_on
        self.t_wifi.set_state(wifi_on, ssid if wifi_on else "Disconnected")
        self.t_bt.set_state(bt_on, "On" if bt_on else "Off")
        if br is not None:
            self._updating_sliders = True
            self.sl_bright.setValue(br)
            self.lbl_bright.setText(f"{br}%")
            self._updating_sliders = False

    def _on_brightness_changed(self, val: int) -> None:
        if self._updating_sliders:
            return
        self.lbl_bright.setText(f"{val}%")
        win32.set_brightness(val)

    def _on_volume_changed(self, val: int) -> None:
        if self._updating_sliders:
            return
        self.lbl_vol.setText(f"{val}%")
        delta = val - self._last_vol
        if abs(delta) >= 2:
            self.monitor.step_volume(2 if delta > 0 else -2)
            self._last_vol = val

    def _open_uri(self, uri: str) -> None:
        self.hide()
        win32.launch_target(uri)

    def _open_native_qs(self) -> None:
        self.hide()
        win32.open_quick_settings()

    def _toggle_fps_hud(self) -> None:
        self._settings.gaming_fps_overlay = not self._settings.gaming_fps_overlay
        self.db.save_settings(self._settings)
        self.apply_settings(self._settings)
        self.settings_changed.emit(self._settings)

    def _toggle_sleep(self) -> None:
        self._settings.companion_sleeping = not self._settings.companion_sleeping
        self.db.save_settings(self._settings)
        self.apply_settings(self._settings)
        self.settings_changed.emit(self._settings)

    def _on_toggle_taskbar(self) -> None:
        self.toggle_taskbar_requested.emit()
        self.hide()

    def popup_above(self, anchor_x: int, anchor_top_y: int) -> None:
        sx, sy, sw, _sh = win32.get_screen_geometry()
        x = max(sx + 12, min(sx + sw - self.width() - 12, anchor_x - self.width() + 18))
        y = max(sy + 12, anchor_top_y - self.height() - 10)
        self.move(x, y)
        self.refresh_hardware_async()
        self.show()
        self.raise_()
        self.activateWindow()
