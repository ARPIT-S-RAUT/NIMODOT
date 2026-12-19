"""Sleek OLED Liquid Glass bottom dock with System Tray popup, hover slide-up Control Center & vector icons."""
from __future__ import annotations

import time

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QFont, QIcon
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.database import Database
from ..core.models import AppSettings, SystemTelemetry
from ..core.themes import get_theme
from ..services import win32
from ..services.monitor import SystemMonitorService
from ..services.taskbar import TaskbarService
from .control_center import ControlCenterWindow
from .controls import VectorIconButton
from .glass import LiquidGlassPanel, build_pill_stylesheet


def _icon_for_app(name: str, path: str) -> str:
    s = f"{name} {path}".lower()
    if "explorer" in s:
        return "folder"
    if "wt" in s or "terminal" in s or "powershell" in s or "cmd" in s:
        return "terminal"
    if "edge" in s or "chrome" in s or "firefox" in s or "browser" in s or "brave" in s:
        return "browser"
    if "note" in s or "code" in s:
        return "note"
    if "setting" in s:
        return "settings"
    return "grid"


class TrayOverflowPopup(QWidget):
    """OLED Liquid Glass System Tray popup showing background apps & native tray access."""

    open_settings_requested = Signal()
    toggle_taskbar_requested = Signal()
    exit_requested = Signal()

    def __init__(self, db: Database) -> None:
        super().__init__(None)
        self.db = db
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.Popup
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(268, 224)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.glass = LiquidGlassPanel(self, radius=18.0, opacity=0.96, pure_oled=True)
        outer.addWidget(self.glass)

        lay = QVBoxLayout(self.glass)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        hdr = QHBoxLayout()
        t = QLabel("System Tray")
        t.setFont(QFont("Segoe UI Variable Display", 10, QFont.Weight.Bold))
        hdr.addWidget(t)
        hdr.addStretch(1)
        b_nat = QPushButton("Native Tray")
        b_nat.setStyleSheet("padding: 3px 8px; font-size: 9px; border-radius: 8px;")
        b_nat.clicked.connect(lambda: (self.hide(), win32.open_native_tray_overflow()))
        hdr.addWidget(b_nat)
        lay.addLayout(hdr)

        self.apps_grid = QGridLayout()
        self.apps_grid.setSpacing(6)
        lay.addLayout(self.apps_grid)
        lay.addStretch(1)

        foot = QHBoxLayout()
        foot.setSpacing(6)
        b_cfg = QPushButton("Settings")
        b_cfg.setStyleSheet("padding: 5px; font-size: 10px;")
        b_cfg.clicked.connect(lambda: (self.hide(), self.open_settings_requested.emit()))
        b_tb = QPushButton("Taskbar")
        b_tb.setStyleSheet("padding: 5px; font-size: 10px;")
        b_tb.clicked.connect(lambda: (self.hide(), self.toggle_taskbar_requested.emit()))
        b_ex = QPushButton("Exit")
        b_ex.setStyleSheet("padding: 5px; font-size: 10px; color: #FB7185;")
        b_ex.clicked.connect(lambda: (self.hide(), self.exit_requested.emit()))
        for b in (b_cfg, b_tb, b_ex):
            foot.addWidget(b, 1)
        lay.addLayout(foot)

    def popup_above(self, anchor_x: int, anchor_y: int) -> None:
        s = self.db.load_settings()
        self.setStyleSheet(build_pill_stylesheet(s.theme))
        self.glass.apply_style(theme_id=s.theme, opacity=0.96, pure_oled=(s.theme == "obsidian"))
        while self.apps_grid.count():
            it = self.apps_grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

        apps = win32.get_background_apps()
        if not apps:
            lbl = QLabel("No background apps detected")
            lbl.setProperty("role", "muted")
            lbl.setFont(QFont("Segoe UI Variable Text", 8))
            self.apps_grid.addWidget(lbl, 0, 0, 1, 2)
        else:
            for i, a in enumerate(apps[:6]):
                btn = VectorIconButton(
                    a["icon"],
                    size=40,
                    icon_size=18,
                    color="#E5E9F0",
                    fill_bg="rgba(255,255,255,14)",
                    hover_bg="rgba(255,255,255,30)",
                    radius=11,
                )
                btn.setToolTip(f"{a['name']} (running)")
                btn.clicked.connect(lambda _c=False, exe=a["exe"]: (self.hide(), win32.launch_target(exe)))
                self.apps_grid.addWidget(btn, i // 4, i % 4)

        sx, sy, sw, _sh = win32.get_screen_geometry()
        x = max(sx + 12, min(sx + sw - self.width() - 12, anchor_x - self.width() // 2))
        y = max(sy + 12, anchor_y - self.height() - 10)
        self.move(x, y)
        self.show()
        self.raise_()


class HoverCapsule(QWidget):
    """Right-side dock status capsule that triggers smooth Control Center hover slide-up."""

    hovered_in = Signal()
    hovered_out = Signal()

    def enterEvent(self, e) -> None:
        self.hovered_in.emit()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self.hovered_out.emit()
        super().leaveEvent(e)


class DockWindow(QWidget):
    open_settings_requested = Signal()
    settings_changed = Signal(object)
    exit_requested = Signal()

    def __init__(self, db: Database, taskbar: TaskbarService, monitor: SystemMonitorService) -> None:
        super().__init__(None)
        self.db = db
        self.taskbar = taskbar
        self.monitor = monitor
        self._settings = db.load_settings()

        self.setWindowTitle("NIMODOT Dock")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.glass = LiquidGlassPanel(
            self,
            radius=20.0,
            opacity=self._settings.glass_opacity,
            theme_id=self._settings.theme,
            enable_sheen=self._settings.enable_cursor_sheen,
            enable_specular=self._settings.enable_specular_border,
        )
        outer.addWidget(self.glass)

        self.row = QHBoxLayout(self.glass)
        self.row.setContentsMargins(10, 6, 10, 6)
        self.row.setSpacing(6)

        self.btn_start = VectorIconButton("grid", size=38, icon_size=17, color="#FFFFFF", fill_bg="rgba(255,255,255,14)", radius=12)
        self.btn_start.setToolTip("Start")
        self.btn_start.clicked.connect(lambda: win32.tap_key(win32.VK_LWIN))
        self.row.addWidget(self.btn_start)

        self.btn_search = VectorIconButton("search", size=38, icon_size=16, color="#D5DAE3", radius=12)
        self.btn_search.setToolTip("Search")
        self.btn_search.clicked.connect(lambda: win32.tap_key_combo(win32.VK_LWIN, win32.VK_S))
        self.row.addWidget(self.btn_search)

        self.row.addWidget(self._make_divider())

        self.pinned_lay = QHBoxLayout()
        self.pinned_lay.setSpacing(6)
        self.row.addLayout(self.pinned_lay)

        self.run_div = self._make_divider()
        self.row.addWidget(self.run_div)
        self.run_lay = QHBoxLayout()
        self.run_lay.setSpacing(6)
        self.row.addLayout(self.run_lay)

        self.stat_div = self._make_divider()
        self.row.addWidget(self.stat_div)

        # System Tray ^ overflow button
        self.btn_tray = VectorIconButton("chevron_up", size=28, icon_size=13, color="#D5DAE3", radius=10)
        self.btn_tray.setToolTip("System Tray (Background Apps)")
        self.btn_tray.clicked.connect(self._toggle_tray_popup)
        self.row.addWidget(self.btn_tray)

        self.tray_popup = TrayOverflowPopup(db)
        self.tray_popup.open_settings_requested.connect(self.open_settings_requested.emit)
        self.tray_popup.toggle_taskbar_requested.connect(self._toggle_replace_taskbar)
        self.tray_popup.exit_requested.connect(self.exit_requested.emit)

        self.control_center = ControlCenterWindow(db, monitor)
        self.control_center.open_settings_requested.connect(self.open_settings_requested.emit)
        self.control_center.settings_changed.connect(self.settings_changed.emit)
        self.control_center.toggle_taskbar_requested.connect(self._toggle_replace_taskbar)

        # Hover-activated Control Center Status Capsule
        self.stat_widget = HoverCapsule()
        self.stat_widget.hovered_in.connect(self._open_cc_hover)
        self.stat_widget.hovered_out.connect(self.control_center.schedule_auto_hide)
        sr = QHBoxLayout(self.stat_widget)
        sr.setContentsMargins(4, 2, 4, 2)
        sr.setSpacing(7)

        self.btn_wifi = VectorIconButton("wifi", size=26, icon_size=14, color="#D5DAE3")
        self.btn_wifi.setToolTip("Control Center (Wi-Fi / Bluetooth / Brightness)")
        self.btn_wifi.clicked.connect(self._toggle_control_center)
        sr.addWidget(self.btn_wifi)

        self.btn_mute = VectorIconButton("volume", size=26, icon_size=14, color="#D5DAE3")
        self.btn_mute.setToolTip("Volume / Control Center")
        self.btn_mute.clicked.connect(self._toggle_control_center)
        sr.addWidget(self.btn_mute)

        self.lbl_bat = QLabel("100%")
        self.lbl_bat.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.DemiBold))
        self.lbl_bat.setStyleSheet("color: #C7CDD8;")
        sr.addWidget(self.lbl_bat)

        clk = QVBoxLayout()
        clk.setSpacing(0)
        self.lbl_clock = QLabel("16:10")
        self.lbl_clock.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.DemiBold))
        self.lbl_clock.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.lbl_date = QLabel("19 Dec")
        self.lbl_date.setProperty("role", "muted")
        self.lbl_date.setFont(QFont("Segoe UI Variable Text", 7))
        self.lbl_date.setAlignment(Qt.AlignmentFlag.AlignRight)
        clk.addWidget(self.lbl_clock)
        clk.addWidget(self.lbl_date)
        sr.addLayout(clk)

        btn_cfg = VectorIconButton("settings", size=26, icon_size=14, color="#D5DAE3")
        btn_cfg.setToolTip("Settings")
        btn_cfg.clicked.connect(self.open_settings_requested.emit)
        sr.addWidget(btn_cfg)

        self.row.addWidget(self.stat_widget)

        self._timer = QTimer(self)
        self._timer.setInterval(1200)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

        self.apply_settings(self._settings)
        self._tick()

    def _make_divider(self) -> QFrame:
        line = QFrame()
        line.setFixedSize(1, 22)
        line.setStyleSheet("background: rgba(255,255,255,26);")
        return line

    def apply_settings(self, s: AppSettings) -> None:
        self._settings = s
        self.setVisible(s.dock_enabled)
        self.setStyleSheet(build_pill_stylesheet(s.theme))
        self.glass.apply_style(
            theme_id=s.theme,
            opacity=s.glass_opacity,
            enable_sheen=s.enable_cursor_sheen,
            enable_specular=s.enable_specular_border,
        )
        self.stat_widget.setVisible(s.dock_show_status_capsule)
        self.btn_tray.setVisible(s.dock_show_status_capsule)
        self.stat_div.setVisible(s.dock_show_status_capsule)
        self.taskbar.set_native_hidden(s.dock_enabled and s.hide_native_taskbar)
        self.control_center.apply_settings(s)
        self.rebuild_pinned()
        self._reposition()

    def rebuild_pinned(self) -> None:
        while self.pinned_lay.count():
            it = self.pinned_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        sz = max(34, min(46, self._settings.dock_icon_size - 4))
        for app in self.db.get_pinned_apps():
            glyph = _icon_for_app(app.name, app.path)
            b = VectorIconButton(
                glyph,
                size=sz,
                icon_size=int(sz * 0.46),
                color="#E5E9F0",
                fill_bg="rgba(255,255,255,10)",
                hover_bg="rgba(255,255,255,28)",
                radius=11,
            )
            b.setToolTip(app.name)
            b.clicked.connect(lambda _c=False, p=app.path, a=app.arguments: win32.launch_target(p, a))
            self.pinned_lay.addWidget(b)
        self._reposition()

    def _tick(self) -> None:
        self.lbl_clock.setText(time.strftime("%H:%M"))
        self.lbl_date.setText(time.strftime("%d %b"))
        if self._settings.dock_enabled and self._settings.hide_native_taskbar:
            tray = win32.user32.FindWindowW("Shell_TrayWnd", None)
            if tray and win32.user32.IsWindowVisible(tray):
                self.taskbar.set_native_hidden(True)
        self._refresh_running()

    def _refresh_running(self) -> None:
        while self.run_lay.count():
            it = self.run_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if not self._settings.dock_show_running_apps:
            self.run_div.setVisible(False)
            self._reposition()
            return
        wins = self.taskbar.get_running_windows(max_count=8)
        self.run_div.setVisible(bool(wins))
        sz = max(34, min(46, self._settings.dock_icon_size - 4))
        t = get_theme(self._settings.theme)
        for w in wins:
            wrap = QWidget()
            c = QVBoxLayout(wrap)
            c.setContentsMargins(0, 0, 0, 0)
            c.setSpacing(2)
            c.setAlignment(Qt.AlignmentFlag.AlignCenter)
            btn = QPushButton()
            btn.setFixedSize(sz, sz)
            btn.setToolTip(w.title)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if w.icon:
                btn.setIcon(QIcon(w.icon))
                btn.setIconSize(QSize(int(sz * 0.56), int(sz * 0.56)))
            else:
                btn.setText(w.title[:1].upper())
                btn.setFont(QFont("Segoe UI Variable Text", 11, QFont.Weight.Bold))
            bg = "rgba(255,255,255,28)" if w.is_active else "rgba(255,255,255,10)"
            bd = "rgba(255,255,255,58)" if w.is_active else "rgba(255,255,255,18)"
            btn.setStyleSheet(f"padding: 0; border-radius: 11px; background: {bg}; border: 1px solid {bd};")
            btn.clicked.connect(lambda _c=False, h=w.hwnd: self.taskbar.activate_or_toggle(h))
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(lambda pos, b=btn, h=w.hwnd: self._win_menu(b, pos, h))
            dot = QFrame()
            dot.setFixedSize(12 if w.is_active else 4, 2)
            dot.setStyleSheet(f"border-radius: 1px; background: {t.accent_hex if w.is_active else 'rgba(255,255,255,120)'};")
            c.addWidget(btn, 0, Qt.AlignmentFlag.AlignCenter)
            c.addWidget(dot, 0, Qt.AlignmentFlag.AlignCenter)
            self.run_lay.addWidget(wrap)
        self._reposition()

    def _win_menu(self, btn: QWidget, pos, hwnd: int) -> None:
        menu = QMenu(btn)
        a1 = QAction("Focus / Restore", menu)
        a1.triggered.connect(lambda: self.taskbar.activate_or_toggle(hwnd))
        a2 = QAction("Close Window", menu)
        a2.triggered.connect(lambda: self.taskbar.close_window(hwnd))
        menu.addAction(a1)
        menu.addAction(a2)
        menu.exec(btn.mapToGlobal(pos))

    def update_telemetry(self, snap: SystemTelemetry) -> None:
        self.btn_mute.set_icon("mute" if snap.is_muted else "volume")
        self.lbl_bat.setVisible(snap.has_battery)
        self.lbl_bat.setText(f"{snap.battery_percent}%")
        self.control_center.update_telemetry(snap)

    def _open_cc_hover(self) -> None:
        self.control_center.cancel_auto_hide()
        self.control_center.slide_open_above(self.x() + self.width() - 18, self.y())

    def _toggle_control_center(self) -> None:
        if self.control_center._is_open:
            self.control_center.slide_close()
        else:
            self.control_center.slide_open_above(self.x() + self.width() - 18, self.y())

    def _toggle_tray_popup(self) -> None:
        if self.tray_popup.isVisible():
            self.tray_popup.hide()
            return
        pt = self.btn_tray.mapToGlobal(self.btn_tray.rect().center())
        self.tray_popup.popup_above(pt.x(), self.y())

    def _reposition(self) -> None:
        self.adjustSize()
        ax, ay, aw, ah = win32.get_available_geometry()
        sx, sy, sw, sh = win32.get_screen_geometry()
        x = sx + (sw - self.width()) // 2
        y = (sy + sh - self.height() - self._settings.dock_bottom_margin) if self._settings.hide_native_taskbar else (ay + ah - self.height() - max(6, self._settings.dock_bottom_margin - 2))
        self.move(x, y)

    def contextMenuEvent(self, e) -> None:
        menu = QMenu(self)
        a_set = QAction("Open NIMODOT Settings", menu)
        a_set.triggered.connect(self.open_settings_requested.emit)
        a_tb = QAction("Restore Windows Taskbar" if self._settings.hide_native_taskbar else "Replace Windows Taskbar", menu)
        a_tb.triggered.connect(self._toggle_replace_taskbar)
        menu.addAction(a_set)
        menu.addAction(a_tb)
        menu.exec(e.globalPos())

    def _toggle_replace_taskbar(self) -> None:
        self._settings.hide_native_taskbar = not self._settings.hide_native_taskbar
        self.db.save_settings(self._settings)
        self.apply_settings(self._settings)

    def showEvent(self, e) -> None:
        super().showEvent(e)
        win32.set_tool_window(int(self.winId()), no_activate=True)
        self._reposition()
