"""OLED Liquid Glass Control Center with in-panel Wi-Fi/Bluetooth pickers & smooth upward slide animation."""
from __future__ import annotations

import threading

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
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
            bg, fg, sub_fg, bd = QColor("#F2F4F8"), QColor("#0B0D12"), QColor("#4B5563"), QColor(255, 255, 255, 190)
        else:
            bg = QColor(255, 255, 255, 28 if self._hovered else 14)
            fg, sub_fg = QColor("#F3F4F6"), QColor("#8A93A5")
            bd = QColor(255, 255, 255, 42 if self._hovered else 20)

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
    """Smooth slide-up OLED Control Center with inline Wi-Fi & Bluetooth device lists."""

    settings_changed = Signal(object)
    open_settings_requested = Signal()
    toggle_taskbar_requested = Signal()

    PANEL_W, PANEL_H = 344, 344

    def __init__(self, db: Database, monitor: SystemMonitorService) -> None:
        super().__init__(None)
        self.db = db
        self.monitor = monitor
        self._settings = db.load_settings()
        self._last_vol = monitor.latest.volume_percent
        self._updating_sliders = False
        self._slide_anim: QPropertyAnimation | None = None
        self._fade_anim: QPropertyAnimation | None = None
        self._is_open = False

        self.setWindowTitle("NIMODOT Control Center")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(self.PANEL_W, self.PANEL_H)

        self._hide_timer = QTimer(self)
        self._hide_timer.setInterval(180)
        self._hide_timer.timeout.connect(self._check_auto_hide)
        self._anchor_widget: QWidget | None = None
        self._leave_ticks = 0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.glass = LiquidGlassPanel(
            self,
            radius=22.0,
            opacity=0.96,
            theme_id=self._settings.theme,
            enable_sheen=self._settings.enable_cursor_sheen,
            enable_specular=True,
            pure_oled=(self._settings.theme == "obsidian"),
        )
        outer.addWidget(self.glass)

        self.stack = QStackedWidget(self.glass)
        main_lay = QVBoxLayout(self.glass)
        main_lay.setContentsMargins(14, 14, 14, 12)
        main_lay.addWidget(self.stack)

        self.stack.addWidget(self._build_main_page())
        self.stack.addWidget(self._build_wifi_page())
        self.stack.addWidget(self._build_bt_page())

        self.apply_settings(self._settings)

    def _build_main_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        hdr = QHBoxLayout()
        t = QLabel("Control Center")
        t.setFont(QFont("Segoe UI Variable Display", 11, QFont.Weight.Bold))
        hdr.addWidget(t)
        hdr.addStretch(1)
        self.lbl_status = QLabel("100% · 144Hz")
        self.lbl_status.setProperty("role", "muted")
        self.lbl_status.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.DemiBold))
        hdr.addWidget(self.lbl_status)
        lay.addLayout(hdr)

        grid = QGridLayout()
        grid.setSpacing(8)
        self.t_wifi = QuickTileButton("wifi", "Wi-Fi", "Tap for list")
        self.t_wifi.clicked.connect(self._open_wifi_list)
        grid.addWidget(self.t_wifi, 0, 0)

        self.t_bt = QuickTileButton("bluetooth", "Bluetooth", "Tap for list")
        self.t_bt.clicked.connect(self._open_bt_list)
        grid.addWidget(self.t_bt, 0, 1)

        self.t_air = QuickTileButton("airplane", "Airplane", "Settings")
        self.t_air.clicked.connect(lambda: (self.slide_close(), win32.launch_target("ms-settings:network-airplanemode")))
        grid.addWidget(self.t_air, 0, 2)

        self.t_night = QuickTileButton("sun", "Night Light", "Display")
        self.t_night.clicked.connect(lambda: (self.slide_close(), win32.launch_target("ms-settings:nightlight")))
        grid.addWidget(self.t_night, 1, 0)

        self.t_game = QuickTileButton("fps", "FPS HUD", "Off")
        self.t_game.clicked.connect(self._toggle_fps_hud)
        grid.addWidget(self.t_game, 1, 1)

        self.t_quiet = QuickTileButton("moon", "Nimo Sleep", "Awake")
        self.t_quiet.clicked.connect(self._toggle_sleep)
        grid.addWidget(self.t_quiet, 1, 2)
        lay.addLayout(grid)

        # Brightness slider
        b_card = QFrame()
        b_card.setObjectName("SliderCardB")
        b_card.setStyleSheet("QFrame#SliderCardB { background: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,16); border-radius: 14px; }")
        bl = QHBoxLayout(b_card)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(10)
        bl.addWidget(VectorIconButton("sun", size=22, icon_size=14, color="#E5E7EB"))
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

        # Volume slider
        v_card = QFrame()
        v_card.setObjectName("SliderCardV")
        v_card.setStyleSheet("QFrame#SliderCardV { background: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,16); border-radius: 14px; }")
        vl = QHBoxLayout(v_card)
        vl.setContentsMargins(12, 8, 12, 8)
        vl.setSpacing(10)
        self.v_ico = VectorIconButton("volume", size=22, icon_size=14, color="#E5E7EB")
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

        # Bottom quick actions
        foot = QHBoxLayout()
        foot.setSpacing(6)
        btn_qs = QPushButton("Win Quick")
        btn_qs.setStyleSheet("padding: 6px 10px; font-size: 10px; border-radius: 10px;")
        btn_qs.clicked.connect(lambda: (self.slide_close(), win32.open_quick_settings()))
        foot.addWidget(btn_qs)

        self.btn_tb = QPushButton("Show Bar")
        self.btn_tb.setStyleSheet("padding: 6px 10px; font-size: 10px; border-radius: 10px;")
        self.btn_tb.clicked.connect(lambda: (self.toggle_taskbar_requested.emit(), self.slide_close()))
        foot.addWidget(self.btn_tb)
        foot.addStretch(1)

        b_tm = VectorIconButton("taskmgr", size=28, icon_size=14, color="#D5DAE3", fill_bg="rgba(255,255,255,14)", radius=10)
        b_tm.setToolTip("Task Manager")
        b_tm.clicked.connect(lambda: (self.slide_close(), win32.open_task_manager()))
        foot.addWidget(b_tm)

        b_lock = VectorIconButton("lock", size=28, icon_size=13, color="#D5DAE3", fill_bg="rgba(255,255,255,14)", radius=10)
        b_lock.setToolTip("Lock PC")
        b_lock.clicked.connect(lambda: (self.slide_close(), win32.lock_workstation()))
        foot.addWidget(b_lock)

        b_cfg = VectorIconButton("settings", size=28, icon_size=14, color="#D5DAE3", fill_bg="rgba(255,255,255,14)", radius=10)
        b_cfg.setToolTip("Settings")
        b_cfg.clicked.connect(lambda: (self.slide_close(), self.open_settings_requested.emit()))
        foot.addWidget(b_cfg)
        lay.addLayout(foot)
        return w

    def _build_wifi_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        hdr = QHBoxLayout()
        back = VectorIconButton("chevron_left", size=26, icon_size=13, color="#FFFFFF", fill_bg="rgba(255,255,255,14)", radius=9)
        back.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        hdr.addWidget(back)
        hdr.addWidget(QLabel("Wi-Fi Networks"))
        hdr.addStretch(1)
        ref = VectorIconButton("refresh", size=26, icon_size=13, color="#D5DAE3", fill_bg="rgba(255,255,255,14)", radius=9)
        ref.clicked.connect(self._scan_wifi)
        hdr.addWidget(ref)
        lay.addLayout(hdr)

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        self.wifi_list_lay = QVBoxLayout(inner)
        self.wifi_list_lay.setContentsMargins(0, 2, 0, 2)
        self.wifi_list_lay.setSpacing(6)
        sc.viewport().setStyleSheet("background: transparent;")
        sc.setWidget(inner)
        lay.addWidget(sc, 1)

        self.lbl_wifi_msg = QLabel("Scanning nearby networks…")
        self.lbl_wifi_msg.setProperty("role", "muted")
        self.lbl_wifi_msg.setFont(QFont("Segoe UI Variable Text", 8))
        lay.addWidget(self.lbl_wifi_msg)

        more = QPushButton("More Wi-Fi Settings")
        more.setStyleSheet("padding: 6px; font-size: 10px;")
        more.clicked.connect(lambda: (self.slide_close(), win32.launch_target("ms-settings:network-wifi")))
        lay.addWidget(more)
        return w

    def _build_bt_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        hdr = QHBoxLayout()
        back = VectorIconButton("chevron_left", size=26, icon_size=13, color="#FFFFFF", fill_bg="rgba(255,255,255,14)", radius=9)
        back.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        hdr.addWidget(back)
        hdr.addWidget(QLabel("Bluetooth Devices"))
        hdr.addStretch(1)
        ref = VectorIconButton("refresh", size=26, icon_size=13, color="#D5DAE3", fill_bg="rgba(255,255,255,14)", radius=9)
        ref.clicked.connect(self._scan_bt)
        hdr.addWidget(ref)
        lay.addLayout(hdr)

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        self.bt_list_lay = QVBoxLayout(inner)
        self.bt_list_lay.setContentsMargins(0, 2, 0, 2)
        self.bt_list_lay.setSpacing(6)
        sc.viewport().setStyleSheet("background: transparent;")
        sc.setWidget(inner)
        lay.addWidget(sc, 1)

        self.lbl_bt_msg = QLabel("Scanning paired devices…")
        self.lbl_bt_msg.setProperty("role", "muted")
        self.lbl_bt_msg.setFont(QFont("Segoe UI Variable Text", 8))
        lay.addWidget(self.lbl_bt_msg)

        more = QPushButton("Pair New Device in Settings")
        more.setStyleSheet("padding: 6px; font-size: 10px;")
        more.clicked.connect(lambda: (self.slide_close(), win32.launch_target("ms-settings:bluetooth")))
        lay.addWidget(more)
        return w

    def _open_wifi_list(self) -> None:
        self.stack.setCurrentIndex(1)
        self._scan_wifi()

    def _scan_wifi(self) -> None:
        self.lbl_wifi_msg.setText("Scanning nearby networks…")
        def worker() -> None:
            nets = win32.list_wifi_networks()
            QTimer.singleShot(0, lambda: self._populate_wifi(nets))
        threading.Thread(target=worker, daemon=True).start()

    def _populate_wifi(self, nets: list[dict]) -> None:
        while self.wifi_list_lay.count():
            it = self.wifi_list_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if not nets:
            self.lbl_wifi_msg.setText("No Wi-Fi networks found (adapter off or desktop).")
            return
        for n in nets:
            btn = QPushButton()
            status = "Connected" if n["connected"] else f"{n['signal']}%"
            btn.setText(f"{n['ssid']}   ·   {status}")
            btn.setFixedHeight(36)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if n["connected"]:
                btn.setStyleSheet("text-align: left; padding: 0 12px; background: #F2F4F8; color: #0B0D12; border-radius: 10px; font-weight: 700; border: none;")
            else:
                btn.setStyleSheet("text-align: left; padding: 0 12px; background: rgba(255,255,255,14); color: #F3F4F6; border-radius: 10px; border: 1px solid rgba(255,255,255,20);")
            btn.clicked.connect(lambda _c=False, ssid=n["ssid"]: self._connect_wifi(ssid))
            self.wifi_list_lay.addWidget(btn)
        self.wifi_list_lay.addStretch(1)
        self.lbl_wifi_msg.setText(f"Found {len(nets)} network(s) — tap a saved network to connect.")

    def _connect_wifi(self, ssid: str) -> None:
        self.lbl_wifi_msg.setText(f"Connecting to {ssid}…")
        def worker() -> None:
            _ok, msg = win32.connect_wifi_network(ssid)
            QTimer.singleShot(0, lambda: self.lbl_wifi_msg.setText(msg))
        threading.Thread(target=worker, daemon=True).start()

    def _open_bt_list(self) -> None:
        self.stack.setCurrentIndex(2)
        self._scan_bt()

    def _scan_bt(self) -> None:
        self.lbl_bt_msg.setText("Loading Bluetooth devices…")
        def worker() -> None:
            devs = win32.list_bluetooth_devices()
            QTimer.singleShot(0, lambda: self._populate_bt(devs))
        threading.Thread(target=worker, daemon=True).start()

    def _populate_bt(self, devs: list[dict]) -> None:
        while self.bt_list_lay.count():
            it = self.bt_list_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if not devs:
            self.lbl_bt_msg.setText("No paired Bluetooth devices detected.")
            return
        for d in devs:
            row = QPushButton()
            badge = "Ready" if d["connected"] else d["status"]
            row.setText(f"{d['name'][:26]}   ·   {badge}")
            row.setFixedHeight(36)
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            if d["connected"]:
                row.setStyleSheet("text-align: left; padding: 0 12px; background: #F2F4F8; color: #0B0D12; border-radius: 10px; font-weight: 600; border: none;")
            else:
                row.setStyleSheet("text-align: left; padding: 0 12px; background: rgba(255,255,255,14); color: #F3F4F6; border-radius: 10px; border: 1px solid rgba(255,255,255,20);")
            row.clicked.connect(lambda: (self.slide_close(), win32.launch_target("ms-settings:bluetooth")))
            self.bt_list_lay.addWidget(row)
        self.bt_list_lay.addStretch(1)
        self.lbl_bt_msg.setText(f"{len(devs)} paired device(s) — tap to manage in Bluetooth.")

    def apply_settings(self, s: AppSettings) -> None:
        self._settings = s
        self.setStyleSheet(build_pill_stylesheet(s.theme))
        self.glass.apply_style(theme_id=s.theme, opacity=0.96, pure_oled=(s.theme == "obsidian"))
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
        def worker() -> None:
            wifi_on, ssid = win32.get_wifi_status()
            bt_on = win32.get_bluetooth_enabled()
            br = win32.get_brightness()
            QTimer.singleShot(0, lambda: self._apply_hardware(wifi_on, ssid, bt_on, br))
        threading.Thread(target=worker, daemon=True).start()

    def _apply_hardware(self, wifi_on: bool, ssid: str, bt_on: bool, br: int | None) -> None:
        self.t_wifi.set_state(wifi_on, ssid if wifi_on else "Off")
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

    # ── Smooth Upward Slide Animation (Wi-Fi Icon Hover ONLY) ─────
    def set_anchor_widget(self, widget: QWidget) -> None:
        self._anchor_widget = widget

    def slide_open_above(self, anchor_x: int, anchor_top_y: int) -> None:
        self._leave_ticks = 0
        sx, sy, sw, _sh = win32.get_screen_geometry()
        x = max(sx + 12, min(sx + sw - self.width() - 12, anchor_x - self.width() // 2))
        target_y = max(sy + 12, anchor_top_y - self.height() - 12)
        start_y = target_y + 26

        if self._is_open and self.isVisible():
            return
        self._is_open = True
        self.stack.setCurrentIndex(0)
        self.refresh_hardware_async()
        self.setGeometry(x, start_y, self.PANEL_W, self.PANEL_H)
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self._hide_timer.start()

        self._slide_anim = QPropertyAnimation(self, b"geometry", self)
        self._slide_anim.setDuration(240)
        self._slide_anim.setStartValue(QRect(x, start_y, self.PANEL_W, self.PANEL_H))
        self._slide_anim.setEndValue(QRect(x, target_y, self.PANEL_W, self.PANEL_H))
        self._slide_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide_anim.start()

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(200)
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()

    def slide_close(self) -> None:
        self._hide_timer.stop()
        if not self._is_open:
            return
        self._is_open = False
        cur = self.geometry()
        self._slide_anim = QPropertyAnimation(self, b"geometry", self)
        self._slide_anim.setDuration(170)
        self._slide_anim.setStartValue(cur)
        self._slide_anim.setEndValue(QRect(cur.x(), cur.y() + 24, cur.width(), cur.height()))
        self._slide_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._slide_anim.finished.connect(self.hide)
        self._slide_anim.start()

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(160)
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.start()

    def schedule_auto_hide(self) -> None:
        pass  # Handled continuously by cursor-rect polling timer

    def cancel_auto_hide(self) -> None:
        self._leave_ticks = 0

    def _check_auto_hide(self) -> None:
        if not self._is_open:
            self._hide_timer.stop()
            return
        pos = QCursor.pos()
        inside_panel = self.frameGeometry().adjusted(-8, -8, 8, 18).contains(pos)
        inside_anchor = False
        if self._anchor_widget and self._anchor_widget.isVisible():
            tl = self._anchor_widget.mapToGlobal(self._anchor_widget.rect().topLeft())
            ar = QRect(tl, self._anchor_widget.size()).adjusted(-8, -8, 8, 12)
            inside_anchor = ar.contains(pos)

        if inside_panel or inside_anchor:
            self._leave_ticks = 0
        else:
            self._leave_ticks += 1
            if self._leave_ticks >= 3:  # ~540ms grace period after leaving both
                self.slide_close()

    def enterEvent(self, e) -> None:
        self._leave_ticks = 0
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        super().leaveEvent(e)
