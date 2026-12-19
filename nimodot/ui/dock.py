"""Floating Liquid Glass Custom Dock / Taskbar with hover spring magnification & live apps."""
from __future__ import annotations

import time

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon
from PySide6.QtWidgets import (
    QFrame,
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
from .glass import LiquidGlassPanel, build_pill_stylesheet


class DockIconButton(QPushButton):
    """Tactile dock icon with smooth hover magnification bounce."""

    def __init__(self, base_size: int, tooltip: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._base = base_size
        self._magnify = True
        self._anim: QPropertyAnimation | None = None
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(base_size, base_size)
        self.setIconSize(QSize(int(base_size * 0.56), int(base_size * 0.56)))

    def set_magnify(self, enabled: bool) -> None:
        self._magnify = enabled

    def enterEvent(self, event) -> None:
        if self._magnify:
            self._animate_size(int(self._base * 1.22))
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._animate_size(self._base)
        super().leaveEvent(event)

    def _animate_size(self, target: int) -> None:
        self._anim = QPropertyAnimation(self, b"minimumSize", self)
        self._anim.setDuration(140)
        self._anim.setEndValue(QSize(target, target))
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setMaximumSize(QSize(target, target))
        self._anim.start()


class DockWindow(QWidget):
    open_settings_requested = Signal()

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
            radius=26.0,
            opacity=self._settings.glass_opacity,
            theme_id=self._settings.theme,
            enable_sheen=self._settings.enable_cursor_sheen,
            enable_specular=self._settings.enable_specular_border,
        )
        outer.addWidget(self.glass)

        self.row = QHBoxLayout(self.glass)
        self.row.setContentsMargins(12, 8, 12, 8)
        self.row.setSpacing(6)

        # Static Left: Start + Search
        self.btn_start = DockIconButton(self._settings.dock_icon_size, "Start Menu")
        self.btn_start.setText("⊞")
        self.btn_start.setFont(QFont("Segoe UI", 16))
        self.btn_start.clicked.connect(lambda: win32.tap_key(win32.VK_LWIN))
        self.row.addWidget(self.btn_start)

        self.btn_search = DockIconButton(self._settings.dock_icon_size - 2, "Windows Search")
        self.btn_search.setText("⌕")
        self.btn_search.setFont(QFont("Segoe UI", 16))
        self.btn_search.clicked.connect(lambda: win32.tap_key_combo(win32.VK_LWIN, win32.VK_S))
        self.row.addWidget(self.btn_search)

        self.row.addWidget(self._make_divider())

        self.pinned_container = QHBoxLayout()
        self.pinned_container.setSpacing(6)
        self.row.addLayout(self.pinned_container)

        self.running_div = self._make_divider()
        self.row.addWidget(self.running_div)

        self.running_container = QHBoxLayout()
        self.running_container.setSpacing(6)
        self.row.addLayout(self.running_container)

        # Right Status Capsule
        self.status_div = self._make_divider()
        self.row.addWidget(self.status_div)

        self.status_widget = QWidget()
        sr = QHBoxLayout(self.status_widget)
        sr.setContentsMargins(4, 0, 2, 0)
        sr.setSpacing(8)

        self.btn_mute = QPushButton("🔊")
        self.btn_mute.setFixedSize(30, 34)
        self.btn_mute.setStyleSheet("padding: 0; background: transparent; border: none;")
        self.btn_mute.clicked.connect(self.monitor.toggle_mute)
        sr.addWidget(self.btn_mute)

        self.lbl_bat = QLabel("100%")
        self.lbl_bat.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.DemiBold))
        sr.addWidget(self.lbl_bat)

        clock_col = QVBoxLayout()
        clock_col.setSpacing(0)
        self.lbl_clock = QLabel("12:00")
        self.lbl_clock.setFont(QFont("Segoe UI Variable Text", 10, QFont.Weight.DemiBold))
        self.lbl_clock.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.lbl_date = QLabel("19 Dec")
        self.lbl_date.setProperty("role", "muted")
        self.lbl_date.setFont(QFont("Segoe UI Variable Text", 8))
        self.lbl_date.setAlignment(Qt.AlignmentFlag.AlignRight)
        clock_col.addWidget(self.lbl_clock)
        clock_col.addWidget(self.lbl_date)
        sr.addLayout(clock_col)

        btn_cfg = QPushButton("⚙")
        btn_cfg.setToolTip("NIMODOT Settings")
        btn_cfg.setFixedSize(30, 34)
        btn_cfg.setStyleSheet("padding: 0; background: transparent; border: none; font-size: 14px;")
        btn_cfg.clicked.connect(self.open_settings_requested.emit)
        sr.addWidget(btn_cfg)

        self.row.addWidget(self.status_widget)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(1200)
        self._refresh_timer.timeout.connect(self._tick)
        self._refresh_timer.start()

        self.apply_settings(self._settings)
        self.rebuild_pinned()
        self._tick()

    def _make_divider(self) -> QFrame:
        line = QFrame()
        line.setFixedSize(1, 28)
        line.setStyleSheet("background: rgba(255,255,255,48);")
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
        self.btn_start.set_magnify(s.dock_hover_magnification)
        self.btn_search.set_magnify(s.dock_hover_magnification)
        self.status_widget.setVisible(s.dock_show_status_capsule)
        self.status_div.setVisible(s.dock_show_status_capsule)
        self.taskbar.set_native_hidden(s.dock_enabled and s.hide_native_taskbar)
        self.rebuild_pinned()
        self._reposition()

    def rebuild_pinned(self) -> None:
        while self.pinned_container.count():
            item = self.pinned_container.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        sz = self._settings.dock_icon_size
        for app in self.db.get_pinned_apps():
            btn = DockIconButton(sz, app.name)
            btn.set_magnify(self._settings.dock_hover_magnification)
            btn.setText(app.glyph)
            btn.setFont(QFont("Segoe UI Emoji", max(12, int(sz * 0.36))))
            btn.setStyleSheet(f"padding: 0; border-radius: 14px; border: 1px solid {app.accent}; background: rgba(255,255,255,26);")
            btn.clicked.connect(lambda _c=False, p=app.path, a=app.arguments: win32.launch_target(p, a))
            self.pinned_container.addWidget(btn)
        self._reposition()

    def _tick(self) -> None:
        self.lbl_clock.setText(time.strftime("%H:%M"))
        self.lbl_date.setText(time.strftime("%d %b"))
        self._refresh_running()

    def _refresh_running(self) -> None:
        while self.running_container.count():
            item = self.running_container.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not self._settings.dock_show_running_apps:
            self.running_div.setVisible(False)
            self._reposition()
            return

        windows = self.taskbar.get_running_windows(max_count=8)
        self.running_div.setVisible(bool(windows))
        sz = self._settings.dock_icon_size
        t = get_theme(self._settings.theme)

        for w in windows:
            wrap = QWidget()
            col = QVBoxLayout(wrap)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(2)
            col.setAlignment(Qt.AlignmentFlag.AlignCenter)

            btn = DockIconButton(sz, w.title)
            btn.set_magnify(self._settings.dock_hover_magnification)
            if w.icon:
                btn.setIcon(QIcon(w.icon))
            else:
                btn.setText(w.title[:1].upper())
                btn.setFont(QFont("Segoe UI Variable Text", 12, QFont.Weight.Bold))
            border = t.accent_hex if w.is_active else "rgba(255,255,255,44)"
            bg = "rgba(255,255,255,58)" if w.is_active else "rgba(255,255,255,26)"
            btn.setStyleSheet(f"padding: 0; border-radius: 14px; background: {bg}; border: 1px solid {border};")
            btn.clicked.connect(lambda _c=False, h=w.hwnd: self.taskbar.activate_or_toggle(h))
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda pos, b=btn, h=w.hwnd: self._show_win_menu(b, pos, h)
            )

            dot = QFrame()
            dot.setFixedSize(14 if w.is_active else 5, 3)
            dot.setStyleSheet(f"border-radius: 1px; background: {t.accent_hex if w.is_active else 'rgba(255,255,255,140)'};")
            col.addWidget(btn, 0, Qt.AlignmentFlag.AlignCenter)
            col.addWidget(dot, 0, Qt.AlignmentFlag.AlignCenter)
            self.running_container.addWidget(wrap)

        self._reposition()

    def _show_win_menu(self, btn: QWidget, pos, hwnd: int) -> None:
        menu = QMenu(btn)
        a_focus = QAction("Focus / Restore", menu)
        a_focus.triggered.connect(lambda: self.taskbar.activate_or_toggle(hwnd))
        a_close = QAction("Close Window", menu)
        a_close.triggered.connect(lambda: self.taskbar.close_window(hwnd))
        menu.addAction(a_focus)
        menu.addAction(a_close)
        menu.exec(btn.mapToGlobal(pos))

    def update_telemetry(self, snap: SystemTelemetry) -> None:
        self.btn_mute.setText("🔇" if snap.is_muted else "🔊")
        self.lbl_bat.setVisible(snap.has_battery)
        self.lbl_bat.setText(f"⚡{snap.battery_percent}%" if snap.is_charging else f"{snap.battery_percent}%")

    def _reposition(self) -> None:
        self.adjustSize()
        sw, sh = win32.get_screen_size()
        x = (sw - self.width()) // 2
        offset = self._settings.dock_bottom_margin if self._settings.hide_native_taskbar else max(self._settings.dock_bottom_margin, 50)
        y = sh - self.height() - offset
        self.move(x, y)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        win32.set_tool_window(int(self.winId()), no_activate=True)
        self._reposition()
