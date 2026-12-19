"""Draggable Liquid Glass desktop widgets: Clock, System Pulse, Media Deck, Gaming FPS HUD & Quick Note."""
from __future__ import annotations

import time

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..core.database import Database
from ..core.models import AppSettings, MediaState, SystemTelemetry, WidgetConfig
from ..core.themes import get_theme
from ..services import win32
from ..services.media import MediaService
from .glass import LiquidGlassPanel, build_pill_stylesheet
from .island import FpsSparkline


class DesktopWidgetWindow(QWidget):
    open_settings_requested = Signal()

    def __init__(
        self,
        config: WidgetConfig,
        db: Database,
        media: MediaService,
    ) -> None:
        super().__init__(None)
        self.config = config
        self.db = db
        self.media = media
        self._settings = db.load_settings()
        self._drag_offset: QPoint | None = None

        self.setWindowTitle(f"NIMODOT Widget - {config.type}")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnBottomHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        heights = {
            "clock": 162,
            "system_pulse": 176,
            "media_deck": 162,
            "gaming_fps": 172,
            "quick_note": 196,
        }
        self.setFixedSize(256, heights.get(config.type, 168))
        self.move(config.left, config.top)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.glass = LiquidGlassPanel(
            self,
            radius=24.0,
            opacity=self._settings.glass_opacity,
            theme_id=self._settings.theme,
            enable_sheen=self._settings.enable_cursor_sheen,
            enable_specular=self._settings.enable_specular_border,
        )
        outer.addWidget(self.glass)

        self._body = QVBoxLayout(self.glass)
        self._body.setContentsMargins(18, 14, 18, 14)
        self._body.setSpacing(6)

        self._build_content()

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._update_clock)
        if config.type == "clock":
            self._update_clock()
            self._clock_timer.start()

        self.apply_settings(self._settings)

    def _build_content(self) -> None:
        t = self.config.type
        if t == "clock":
            self.lbl_day = QLabel("FRIDAY")
            self.lbl_day.setProperty("role", "accent")
            self.lbl_day.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
            self.lbl_time = QLabel("12:00")
            self.lbl_time.setFont(QFont("Segoe UI Variable Display", 32, QFont.Weight.Light))
            self.lbl_date = QLabel("December 19, 2026")
            self.lbl_date.setProperty("role", "muted")
            self.lbl_date.setFont(QFont("Segoe UI Variable Text", 10))
            self.lbl_greet = QLabel("Good afternoon ✦")
            self.lbl_greet.setProperty("role", "muted")
            self.lbl_greet.setFont(QFont("Segoe UI Variable Text", 9))
            self._body.addStretch(1)
            for w in (self.lbl_day, self.lbl_time, self.lbl_date, self.lbl_greet):
                self._body.addWidget(w)
            self._body.addStretch(1)

        elif t == "system_pulse":
            tag = QLabel("SYSTEM PULSE")
            tag.setProperty("role", "accent")
            tag.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
            self._body.addWidget(tag)

            self.sys_cpu_lbl, self.sys_cpu_bar = self._add_metric_row("CPU")
            self.sys_ram_lbl, self.sys_ram_bar = self._add_metric_row("Memory")
            self.sys_pow_lbl = QLabel("Power · AC")
            self.sys_pow_lbl.setProperty("role", "muted")
            self.sys_pow_lbl.setFont(QFont("Segoe UI Variable Text", 9))
            self._body.addSpacing(4)
            self._body.addWidget(self.sys_pow_lbl)

        elif t == "media_deck":
            self.med_app = QLabel("NOW PLAYING")
            self.med_app.setProperty("role", "accent")
            self.med_app.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
            self.med_title = QLabel("Nothing playing")
            self.med_title.setFont(QFont("Segoe UI Variable Text", 11, QFont.Weight.Bold))
            self.med_artist = QLabel("Tap Play to begin")
            self.med_artist.setProperty("role", "muted")
            self.med_artist.setFont(QFont("Segoe UI Variable Text", 9))
            self._body.addWidget(self.med_app)
            self._body.addWidget(self.med_title)
            self._body.addWidget(self.med_artist)
            self._body.addStretch(1)
            btns = QHBoxLayout()
            btns.addStretch(1)
            bp = QPushButton("⏮")
            bp.setFixedSize(34, 30)
            bp.setStyleSheet("padding: 0;")
            bp.clicked.connect(self.media.prev_track)
            self.med_play = QPushButton("▶")
            self.med_play.setProperty("accent", True)
            self.med_play.setFixedSize(44, 30)
            self.med_play.setStyleSheet("padding: 0;")
            self.med_play.clicked.connect(self.media.toggle_play_pause)
            bn = QPushButton("⏭")
            bn.setFixedSize(34, 30)
            bn.setStyleSheet("padding: 0;")
            bn.clicked.connect(self.media.next_track)
            for b in (bp, self.med_play, bn):
                btns.addWidget(b)
            btns.addStretch(1)
            self._body.addLayout(btns)

        elif t == "gaming_fps":
            top = QHBoxLayout()
            tag = QLabel("GAMING FPS HUD")
            tag.setProperty("role", "accent")
            tag.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
            self.fps_src = QLabel("DWM Hz")
            self.fps_src.setProperty("role", "muted")
            self.fps_src.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
            top.addWidget(tag)
            top.addStretch(1)
            top.addWidget(self.fps_src)
            self._body.addLayout(top)

            self.fps_big = QLabel("60 FPS")
            self.fps_big.setFont(QFont("Segoe UI Variable Display", 24, QFont.Weight.Bold))
            self._body.addWidget(self.fps_big)
            self.fps_spark = FpsSparkline()
            self._body.addWidget(self.fps_spark)
            self.fps_sub = QLabel("16.7 ms · CPU 0%")
            self.fps_sub.setProperty("role", "muted")
            self.fps_sub.setFont(QFont("Segoe UI Variable Text", 9))
            self._body.addWidget(self.fps_sub)

        elif t == "quick_note":
            tag = QLabel("QUICK NOTE · SQLITE")
            tag.setProperty("role", "accent")
            tag.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
            self._body.addWidget(tag)
            self.note_edit = QTextEdit()
            self.note_edit.setPlainText(self.config.note_text)
            self.note_edit.setStyleSheet("background: transparent; border: none; padding: 0;")
            self.note_edit.textChanged.connect(self._on_note_changed)
            self._body.addWidget(self.note_edit, 1)

    def _add_metric_row(self, name: str):
        r = QHBoxLayout()
        l1 = QLabel(name)
        l1.setFont(QFont("Segoe UI Variable Text", 10, QFont.Weight.DemiBold))
        l2 = QLabel("0%")
        l2.setProperty("role", "muted")
        l2.setFont(QFont("Segoe UI Variable Text", 9))
        r.addWidget(l1)
        r.addStretch(1)
        r.addWidget(l2)
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setTextVisible(False)
        self._body.addLayout(r)
        self._body.addWidget(bar)
        return l2, bar

    def apply_settings(self, s: AppSettings) -> None:
        self._settings = s
        self.setStyleSheet(build_pill_stylesheet(s.theme))
        self.glass.apply_style(
            theme_id=s.theme,
            opacity=s.glass_opacity,
            enable_sheen=s.enable_cursor_sheen,
            enable_specular=s.enable_specular_border,
        )
        # Keep Gaming FPS HUD floating on top when in Gaming overlay mode
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.config.type == "gaming_fps" and s.gaming_fps_overlay:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags |= Qt.WindowType.WindowStaysOnBottomHint
        if self.windowFlags() != flags:
            self.setWindowFlags(flags)

        should_show = (s.widgets_enabled and self.config.enabled) or (
            self.config.type == "gaming_fps" and s.gaming_fps_overlay
        )
        self.setVisible(should_show)

    def _update_clock(self) -> None:
        now = time.localtime()
        self.lbl_day.setText(time.strftime("%A", now).upper())
        self.lbl_time.setText(time.strftime("%H:%M", now))
        self.lbl_date.setText(time.strftime("%B %d, %Y", now))
        hr = now.tm_hour
        greet = "Good morning ✦" if hr < 12 else ("Good afternoon ✦" if hr < 17 else ("Good evening ✦" if hr < 21 else "Late-night flow ✦"))
        self.lbl_greet.setText(greet)

    def update_telemetry(self, snap: SystemTelemetry) -> None:
        t = get_theme(self._settings.theme)
        if self.config.type == "system_pulse":
            self.sys_cpu_lbl.setText(f"{snap.cpu_percent:.0f}%")
            self.sys_cpu_bar.setValue(int(snap.cpu_percent))
            self.sys_ram_lbl.setText(f"{snap.ram_used_gb:.1f}/{snap.ram_total_gb:.0f} GB")
            self.sys_ram_bar.setValue(int(snap.ram_percent))
            pow_txt = f"Battery {snap.battery_percent}% ({'Charging' if snap.is_charging else 'Discharging'})" if snap.has_battery else "Desktop AC Power"
            self.sys_pow_lbl.setText(f"{pow_txt} · ↓{snap.net_down_mbps:.1f} Mbps")
        elif self.config.type == "gaming_fps":
            self.fps_src.setText(snap.fps_source)
            self.fps_big.setText(f"{int(round(snap.fps_estimate))} FPS")
            self.fps_spark.push(snap.fps_estimate, t.accent_hex)
            gpu = f"GPU {snap.gpu_percent:.0f}%" if snap.gpu_percent is not None else f"{snap.refresh_hz}Hz"
            self.fps_sub.setText(f"{snap.frame_time_ms:.1f} ms · CPU {snap.cpu_percent:.0f}% · {gpu}")

    def update_media(self, m: MediaState) -> None:
        if self.config.type == "media_deck":
            self.med_app.setText((m.source_app or "NOW PLAYING").upper())
            self.med_title.setText(m.title[:26])
            self.med_artist.setText(m.artist[:34])
            self.med_play.setText("⏸" if m.is_playing else "▶")

    def _on_note_changed(self) -> None:
        self.config.note_text = self.note_edit.toPlainText()
        self.db.upsert_widget(self.config)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self.config.locked:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and not self.config.locked:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_offset is not None:
            self._drag_offset = None
            self.config.left = self.x()
            self.config.top = self.y()
            self.db.upsert_widget(self.config)
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        act_lock = QAction("Unlock Position" if self.config.locked else "Lock Position", self)
        act_lock.triggered.connect(self._toggle_lock)
        act_hide = QAction("Hide Widget", self)
        act_hide.triggered.connect(self._hide_self)
        act_set = QAction("Open NIMODOT Settings", self)
        act_set.triggered.connect(self.open_settings_requested.emit)
        menu.addAction(act_lock)
        menu.addAction(act_hide)
        menu.addSeparator()
        menu.addAction(act_set)
        menu.exec(event.globalPos())

    def _toggle_lock(self) -> None:
        self.config.locked = not self.config.locked
        self.db.upsert_widget(self.config)

    def _hide_self(self) -> None:
        self.config.enabled = False
        self.db.upsert_widget(self.config)
        self.hide()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        win32.set_tool_window(int(self.winId()), no_activate=(self.config.type != "quick_note"))
