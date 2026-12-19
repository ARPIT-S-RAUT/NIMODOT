"""Liquid Glass Dynamic Island / Edge Notch with spring animations, Gaming FPS pill & 5 tabs."""
from __future__ import annotations

import os
import random
import time

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.database import Database
from ..core.models import AppSettings, MediaState, SystemTelemetry
from ..core.themes import get_theme
from ..services import win32
from ..services.media import MediaService
from ..services.monitor import SystemMonitorService
from .companion import NimoBotWidget
from .glass import LiquidGlassPanel, build_pill_stylesheet


class MiniEqualizer(QWidget):
    """Animated 4-bar audio visualizer inside the compact Island pill."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(20, 16)
        self._bars = [0.3, 0.7, 0.45, 0.85]
        self._color = QColor("#7DD3FC")
        self._active = False
        self._timer = QTimer(self)
        self._timer.setInterval(95)
        self._timer.timeout.connect(self._step)
        self._timer.start()

    def set_state(self, active: bool, color_hex: str) -> None:
        self._active = active
        self._color = QColor(color_hex)
        self.setVisible(active)

    def _step(self) -> None:
        if not self._active:
            return
        self._bars = [random.uniform(0.22, 1.0) for _ in range(4)]
        self.update()

    def paintEvent(self, _event) -> None:
        if not self._active:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        for i, v in enumerate(self._bars):
            bh = max(3.0, v * (self.height() - 2))
            x = i * 5.0 + 1.0
            y = (self.height() - bh) / 2.0
            painter.drawRoundedRect(x, y, 3.0, bh, 1.5, 1.5)


class FpsSparkline(QWidget):
    """Tiny live FPS / frame-pacing curve chart."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(42)
        self._values: list[float] = [60.0] * 24
        self._color = QColor("#00F5FF")

    def push(self, val: float, color_hex: str) -> None:
        self._values.append(val)
        if len(self._values) > 36:
            self._values = self._values[-36:]
        self._color = QColor(color_hex)
        self.update()

    def paintEvent(self, _event) -> None:
        if len(self._values) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        lo = max(0.0, min(self._values) * 0.85)
        hi = max(lo + 10.0, max(self._values) * 1.1)

        path = QPainterPath()
        for i, v in enumerate(self._values):
            x = (i / max(1, len(self._values) - 1)) * (w - 4) + 2
            y = h - 4 - ((v - lo) / (hi - lo)) * (h - 8)
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)

        p.setPen(QPen(self._color, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)


class IslandWindow(QWidget):
    open_settings_requested = Signal()
    petted = Signal(str)

    COMPACT_W, COMPACT_H = 316, 48
    EXPANDED_W, EXPANDED_H = 548, 198

    def __init__(
        self,
        db: Database,
        monitor: SystemMonitorService,
        media: MediaService,
    ) -> None:
        super().__init__(None)
        self.db = db
        self.monitor = monitor
        self.media = media
        self._settings = db.load_settings()
        self._expanded = False
        self._pinned_open = False
        self._toast_text = ""
        self._focus_secs = self._settings.pomodoro_minutes * 60
        self._focus_running = False
        self._geom_anim: QPropertyAnimation | None = None

        self.setWindowTitle("NIMODOT Island")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAcceptDrops(True)

        # Glass shell filling the window
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.glass = LiquidGlassPanel(
            self,
            radius=24.0,
            opacity=self._settings.glass_opacity,
            theme_id=self._settings.theme,
            enable_sheen=self._settings.enable_cursor_sheen,
            enable_specular=self._settings.enable_specular_border,
            notch_top=(self._settings.island_style == "edge_notch"),
        )
        outer.addWidget(self.glass)

        self._glass_layout = QVBoxLayout(self.glass)
        self._glass_layout.setContentsMargins(10, 6, 12, 6)
        self._glass_layout.setSpacing(0)

        self._build_compact_view()
        self._build_expanded_view()

        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.setInterval(380)
        self._collapse_timer.timeout.connect(self._maybe_collapse)

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.setInterval(2600)
        self._toast_timer.timeout.connect(self._clear_toast)

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._update_compact_text)
        self._clock_timer.start()

        self._focus_timer = QTimer(self)
        self._focus_timer.setInterval(1000)
        self._focus_timer.timeout.connect(self._tick_focus)

        self.apply_settings(self._settings)
        self._set_geometry_immediate(expanded=False)

    # ── UI Builders ───────────────────────────────────────────────
    def _build_compact_view(self) -> None:
        self.compact_widget = QWidget()
        row = QHBoxLayout(self.compact_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        self.nimo_compact = NimoBotWidget(size=36)
        self.nimo_compact.petted.connect(self._on_pet)
        row.addWidget(self.nimo_compact)

        text_col = QVBoxLayout()
        text_col.setSpacing(0)
        self.compact_title = QLabel("Nimo")
        self.compact_title.setFont(QFont("Segoe UI Variable Text", 10, QFont.Weight.DemiBold))
        self.compact_sub = QLabel("Ready")
        self.compact_sub.setProperty("role", "muted")
        self.compact_sub.setFont(QFont("Segoe UI Variable Text", 8))
        text_col.addWidget(self.compact_title)
        text_col.addWidget(self.compact_sub)
        row.addLayout(text_col, 1)

        self.mini_eq = MiniEqualizer()
        self.mini_eq.setVisible(False)
        row.addWidget(self.mini_eq)

        # Gaming FPS pill chip
        self.fps_chip = QLabel("60 FPS")
        self.fps_chip.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        self.fps_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fps_chip.setContentsMargins(7, 2, 7, 2)
        row.addWidget(self.fps_chip)

        self.compact_clock = QLabel("12:00")
        self.compact_clock.setFont(QFont("Segoe UI Variable Text", 10, QFont.Weight.DemiBold))
        row.addWidget(self.compact_clock)

        self._glass_layout.addWidget(self.compact_widget)

    def _build_expanded_view(self) -> None:
        self.expanded_widget = QWidget()
        self.expanded_widget.setVisible(False)
        root = QVBoxLayout(self.expanded_widget)
        root.setContentsMargins(6, 4, 4, 6)
        root.setSpacing(10)

        # Header
        header = QHBoxLayout()
        header.setSpacing(8)

        self.nimo_expanded = NimoBotWidget(size=40)
        self.nimo_expanded.petted.connect(self._on_pet)
        header.addWidget(self.nimo_expanded)

        name_col = QVBoxLayout()
        name_col.setSpacing(0)
        self.exp_name = QLabel("Nimo")
        self.exp_name.setFont(QFont("Segoe UI Variable Text", 11, QFont.Weight.Bold))
        self.exp_mood = QLabel("Ready")
        self.exp_mood.setProperty("role", "muted")
        self.exp_mood.setFont(QFont("Segoe UI Variable Text", 9))
        name_col.addWidget(self.exp_name)
        name_col.addWidget(self.exp_mood)
        header.addLayout(name_col)

        header.addStretch(1)

        # Tab buttons
        self.tab_buttons: list[QPushButton] = []
        for idx, label in enumerate(("Media", "FPS", "Focus", "Shelf", "System")):
            btn = QPushButton(label)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet("padding: 4px 10px; font-size: 11px;")
            btn.clicked.connect(lambda _c=False, i=idx: self._select_tab(i))
            self.tab_buttons.append(btn)
            header.addWidget(btn)

        header.addStretch(1)

        btn_settings = QPushButton("⚙")
        btn_settings.setToolTip("Open NIMODOT Settings")
        btn_settings.setFixedSize(28, 28)
        btn_settings.setStyleSheet("padding: 0; font-size: 13px;")
        btn_settings.clicked.connect(self.open_settings_requested.emit)
        header.addWidget(btn_settings)

        btn_collapse = QPushButton("▴")
        btn_collapse.setToolTip("Collapse")
        btn_collapse.setFixedSize(28, 28)
        btn_collapse.setStyleSheet("padding: 0; font-size: 13px;")
        btn_collapse.clicked.connect(self._force_collapse)
        header.addWidget(btn_collapse)

        root.addLayout(header)

        # Pages
        self.stack = QStackedWidget()
        self.stack.addWidget(self._make_media_tab())
        self.stack.addWidget(self._make_gaming_tab())
        self.stack.addWidget(self._make_focus_tab())
        self.stack.addWidget(self._make_shelf_tab())
        self.stack.addWidget(self._make_system_tab())
        root.addWidget(self.stack, 1)

        self._glass_layout.addWidget(self.expanded_widget)
        self._select_tab(0)

    def _make_media_tab(self) -> QWidget:
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(6, 4, 6, 4)
        row.setSpacing(14)

        art = QLabel("♪")
        art.setFixedSize(68, 68)
        art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        art.setFont(QFont("Segoe UI", 26))
        art.setStyleSheet("background: rgba(255,255,255,26); border-radius: 16px; border: 1px solid rgba(255,255,255,44);")
        row.addWidget(art)

        col = QVBoxLayout()
        col.setSpacing(3)
        self.media_app = QLabel("MEDIA HUB")
        self.media_app.setProperty("role", "accent")
        self.media_app.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        self.media_title = QLabel("Nothing playing")
        self.media_title.setFont(QFont("Segoe UI Variable Text", 12, QFont.Weight.Bold))
        self.media_artist = QLabel("Tap Play or open Spotify / YouTube")
        self.media_artist.setProperty("role", "muted")
        self.media_artist.setFont(QFont("Segoe UI Variable Text", 9))

        vol_row = QHBoxLayout()
        btn_mute = QPushButton("🔊")
        btn_mute.setFixedSize(26, 26)
        btn_mute.setStyleSheet("padding: 0;")
        btn_mute.clicked.connect(self.monitor.toggle_mute)
        btn_vol_dn = QPushButton("−")
        btn_vol_dn.setFixedSize(26, 26)
        btn_vol_dn.setStyleSheet("padding: 0;")
        btn_vol_dn.clicked.connect(lambda: self.monitor.step_volume(-4))
        btn_vol_up = QPushButton("+")
        btn_vol_up.setFixedSize(26, 26)
        btn_vol_up.setStyleSheet("padding: 0;")
        btn_vol_up.clicked.connect(lambda: self.monitor.step_volume(4))
        self.vol_label = QLabel("Vol")
        self.vol_label.setProperty("role", "muted")
        self.vol_label.setFont(QFont("Segoe UI Variable Text", 9))
        vol_row.addWidget(btn_mute)
        vol_row.addWidget(btn_vol_dn)
        vol_row.addWidget(btn_vol_up)
        vol_row.addWidget(self.vol_label)
        vol_row.addStretch(1)

        col.addWidget(self.media_app)
        col.addWidget(self.media_title)
        col.addWidget(self.media_artist)
        col.addSpacing(4)
        col.addLayout(vol_row)
        row.addLayout(col, 1)

        controls = QHBoxLayout()
        controls.setSpacing(6)
        btn_prev = QPushButton("⏮")
        btn_prev.setFixedSize(36, 36)
        btn_prev.setStyleSheet("padding: 0; font-size: 14px;")
        btn_prev.clicked.connect(self.media.prev_track)

        self.btn_play = QPushButton("▶")
        self.btn_play.setProperty("accent", True)
        self.btn_play.setFixedSize(44, 44)
        self.btn_play.setStyleSheet("padding: 0; font-size: 16px; border-radius: 22px;")
        self.btn_play.clicked.connect(self.media.toggle_play_pause)

        btn_next = QPushButton("⏭")
        btn_next.setFixedSize(36, 36)
        btn_next.setStyleSheet("padding: 0; font-size: 14px;")
        btn_next.clicked.connect(self.media.next_track)

        controls.addWidget(btn_prev)
        controls.addWidget(self.btn_play)
        controls.addWidget(btn_next)
        row.addLayout(controls)
        return w

    def _make_gaming_tab(self) -> QWidget:
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(8, 4, 8, 4)
        row.setSpacing(14)

        left = QVBoxLayout()
        left.setSpacing(2)
        tag = QLabel("GAMING TELEMETRY")
        tag.setProperty("role", "accent")
        tag.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        self.game_fps_big = QLabel("60 FPS")
        self.game_fps_big.setFont(QFont("Segoe UI Variable Display", 24, QFont.Weight.Bold))
        self.game_fps_meta = QLabel("16.7 ms · DWM Hz")
        self.game_fps_meta.setProperty("role", "muted")
        self.game_fps_meta.setFont(QFont("Segoe UI Variable Text", 9))
        left.addWidget(tag)
        left.addWidget(self.game_fps_big)
        left.addWidget(self.game_fps_meta)
        row.addLayout(left)

        right = QVBoxLayout()
        right.setSpacing(6)
        self.fps_spark = FpsSparkline()
        right.addWidget(self.fps_spark)
        stats_row = QHBoxLayout()
        self.game_cpu_lbl = QLabel("CPU 0%")
        self.game_gpu_lbl = QLabel("GPU N/A")
        self.game_ram_lbl = QLabel("RAM 0%")
        for lbl in (self.game_cpu_lbl, self.game_gpu_lbl, self.game_ram_lbl):
            lbl.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.DemiBold))
            stats_row.addWidget(lbl)
        right.addLayout(stats_row)
        row.addLayout(right, 1)
        return w

    def _make_focus_tab(self) -> QWidget:
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(8, 4, 8, 4)

        left = QVBoxLayout()
        tag = QLabel("DEEP FOCUS SESSION")
        tag.setProperty("role", "accent")
        tag.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        self.focus_time = QLabel("25:00")
        self.focus_time.setFont(QFont("Segoe UI Variable Display", 28, QFont.Weight.Light))
        self.focus_sub = QLabel("Ready when you are — Nimo is watching.")
        self.focus_sub.setProperty("role", "muted")
        self.focus_sub.setFont(QFont("Segoe UI Variable Text", 9))
        left.addWidget(tag)
        left.addWidget(self.focus_time)
        left.addWidget(self.focus_sub)
        row.addLayout(left, 1)

        btns = QHBoxLayout()
        btns.setSpacing(6)
        self.focus_toggle_btn = QPushButton("Start")
        self.focus_toggle_btn.setProperty("accent", True)
        self.focus_toggle_btn.clicked.connect(self._toggle_focus)
        btn_reset = QPushButton("Reset")
        btn_reset.clicked.connect(self._reset_focus)
        btn_15 = QPushButton("15m")
        btn_15.clicked.connect(lambda: self._set_focus_mins(15))
        btn_25 = QPushButton("25m")
        btn_25.clicked.connect(lambda: self._set_focus_mins(25))
        for b in (self.focus_toggle_btn, btn_reset, btn_15, btn_25):
            btns.addWidget(b)
        row.addLayout(btns)
        return w

    def _make_shelf_tab(self) -> QWidget:
        w = QWidget()
        col = QVBoxLayout(w)
        col.setContentsMargins(4, 2, 4, 2)
        col.setSpacing(6)

        self.shelf_scroll = QScrollArea()
        self.shelf_scroll.setWidgetResizable(True)
        self.shelf_scroll.setFixedHeight(78)
        self.shelf_inner = QWidget()
        self.shelf_row = QHBoxLayout(self.shelf_inner)
        self.shelf_row.setContentsMargins(4, 4, 4, 4)
        self.shelf_row.setSpacing(8)
        self.shelf_scroll.setWidget(self.shelf_inner)
        col.addWidget(self.shelf_scroll)

        bot = QHBoxLayout()
        hint = QLabel("Drop any file onto the Island to stash it in SQLite.")
        hint.setProperty("role", "muted")
        hint.setFont(QFont("Segoe UI Variable Text", 9))
        btn_clear = QPushButton("Clear Shelf")
        btn_clear.setStyleSheet("padding: 4px 10px; font-size: 11px;")
        btn_clear.clicked.connect(self._clear_shelf)
        bot.addWidget(hint, 1)
        bot.addWidget(btn_clear)
        col.addLayout(bot)
        self.refresh_shelf()
        return w

    def _make_system_tab(self) -> QWidget:
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(6, 4, 6, 4)
        row.setSpacing(10)

        def make_card(title: str):
            frame = QFrame()
            frame.setStyleSheet("background: rgba(255,255,255,20); border-radius: 14px; border: 1px solid rgba(255,255,255,30);")
            c = QVBoxLayout(frame)
            c.setContentsMargins(12, 8, 12, 8)
            lbl_t = QLabel(title)
            lbl_t.setProperty("role", "accent")
            lbl_t.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
            lbl_v = QLabel("0%")
            lbl_v.setFont(QFont("Segoe UI Variable Display", 17, QFont.Weight.Bold))
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            c.addWidget(lbl_t)
            c.addWidget(lbl_v)
            c.addWidget(bar)
            row.addWidget(frame, 1)
            return lbl_v, bar

        self.sys_cpu_val, self.sys_cpu_bar = make_card("CPU")
        self.sys_ram_val, self.sys_ram_bar = make_card("MEMORY")
        self.sys_bat_val, self.sys_bat_bar = make_card("POWER")

        actions = QVBoxLayout()
        btn_desk = QPushButton("Desktop")
        btn_desk.setStyleSheet("padding: 5px 10px; font-size: 11px;")
        btn_desk.clicked.connect(lambda: win32.tap_key_combo(win32.VK_LWIN, win32.VK_D))
        btn_search = QPushButton("Search")
        btn_search.setStyleSheet("padding: 5px 10px; font-size: 11px;")
        btn_search.clicked.connect(lambda: win32.tap_key_combo(win32.VK_LWIN, win32.VK_S))
        actions.addWidget(btn_desk)
        actions.addWidget(btn_search)
        row.addLayout(actions)
        return w

    # ── Updates & State ───────────────────────────────────────────
    def apply_settings(self, s: AppSettings) -> None:
        self._settings = s
        self.setVisible(s.island_enabled)
        t = get_theme(s.theme)
        self.setStyleSheet(build_pill_stylesheet(s.theme))
        self.glass.apply_style(
            theme_id=s.theme,
            opacity=s.glass_opacity,
            radius=28.0 if self._expanded else 24.0,
            enable_sheen=s.enable_cursor_sheen,
            enable_specular=s.enable_specular_border,
            notch_top=(s.island_style == "edge_notch"),
        )
        self.nimo_compact.setVisible(s.companion_enabled)
        self.nimo_expanded.setVisible(s.companion_enabled)
        for bot in (self.nimo_compact, self.nimo_expanded):
            bot.apply_settings(s.theme, s.companion_mood, s.companion_sleeping, s.companion_follow_cursor, s.companion_react_music)

        self.exp_name.setText(s.companion_name or "Nimo")
        self.compact_clock.setVisible(s.island_show_clock)
        self.fps_chip.setVisible(s.island_show_fps_pill)
        self.fps_chip.setStyleSheet(
            f"background: rgba(255,255,255,26); color: {t.accent_hex}; border-radius: 9px; padding: 2px 7px; border: 1px solid {t.accent_hex};"
        )
        self._reposition_target(animated=False)
        self._update_compact_text()

    def update_telemetry(self, snap: SystemTelemetry) -> None:
        t = get_theme(self._settings.theme)
        fps_int = int(round(snap.fps_estimate))
        self.fps_chip.setText(f"{fps_int} FPS")
        self.game_fps_big.setText(f"{fps_int} FPS")
        self.game_fps_meta.setText(f"{snap.frame_time_ms:.1f} ms · {snap.fps_source} ({snap.refresh_hz}Hz)")
        self.fps_spark.push(snap.fps_estimate, t.accent_hex)
        self.game_cpu_lbl.setText(f"CPU {snap.cpu_percent:.0f}%")
        self.game_ram_lbl.setText(f"RAM {snap.ram_percent:.0f}%")
        self.game_gpu_lbl.setText(f"GPU {snap.gpu_percent:.0f}%" if snap.gpu_percent is not None else "GPU Auto")

        self.sys_cpu_val.setText(f"{snap.cpu_percent:.0f}%")
        self.sys_cpu_bar.setValue(int(snap.cpu_percent))
        self.sys_ram_val.setText(f"{snap.ram_percent:.0f}%")
        self.sys_ram_bar.setValue(int(snap.ram_percent))
        self.sys_bat_val.setText(f"{snap.battery_percent}%" if snap.has_battery else "AC")
        self.sys_bat_bar.setValue(snap.battery_percent if snap.has_battery else 100)
        self.vol_label.setText("Muted" if snap.is_muted else f"Vol {snap.volume_percent}%")

        is_gaming = self._settings.gaming_mode_auto and (snap.fullscreen_app or self._settings.companion_mood == "gaming")
        for bot in (self.nimo_compact, self.nimo_expanded):
            bot.update_context(self.media.latest.is_playing, snap.cpu_percent, snap.is_charging and snap.has_battery, is_gaming)
        self.exp_mood.setText(self.nimo_expanded.current_mood_label)

    def update_media(self, m: MediaState) -> None:
        t = get_theme(self._settings.theme)
        self.media_app.setText((m.source_app or "MEDIA HUB").upper())
        self.media_title.setText(m.title)
        self.media_artist.setText(m.artist)
        self.btn_play.setText("⏸" if m.is_playing else "▶")
        self.mini_eq.set_state(m.is_playing and self._settings.island_show_visualizer, t.accent_hex)
        self._update_compact_text()

    def show_toast(self, msg: str) -> None:
        self._toast_text = msg
        self._update_compact_text()
        self._toast_timer.start()

    def _clear_toast(self) -> None:
        self._toast_text = ""
        self._update_compact_text()

    def _update_compact_text(self) -> None:
        self.compact_clock.setText(time.strftime("%H:%M"))
        if self._toast_text:
            self.compact_title.setText(self._toast_text)
            self.compact_sub.setText(self._settings.companion_name)
            return
        if self._focus_running:
            m, s = divmod(self._focus_secs, 60)
            self.compact_title.setText(f"Focus {m:02d}:{s:02d}")
            self.compact_sub.setText("Stay locked in")
            return
        if self.media.latest.is_playing and self.media.latest.has_session:
            self.compact_title.setText(self.media.latest.title[:22])
            self.compact_sub.setText(self.media.latest.source_app or "Playing")
            return
        self.compact_title.setText(self._settings.companion_name or "Nimo")
        self.compact_sub.setText(self.nimo_compact.current_mood_label)

    # ── Tabs, Shelf & Focus ───────────────────────────────────────
    def _select_tab(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.tab_buttons):
            btn.setProperty("accent", i == index)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def refresh_shelf(self) -> None:
        while self.shelf_row.count():
            item = self.shelf_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        items = self.db.get_shelf()
        if not items:
            lbl = QLabel("Shelf is empty — drag files here!")
            lbl.setProperty("role", "muted")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.shelf_row.addWidget(lbl, 1)
            return
        for it in items:
            btn = QPushButton(f"📄 {it.name[:16]}")
            btn.setToolTip(it.path)
            btn.clicked.connect(lambda _c=False, p=it.path: win32.launch_target(p))
            self.shelf_row.addWidget(btn)
        self.shelf_row.addStretch(1)

    def _clear_shelf(self) -> None:
        self.db.clear_shelf()
        self.refresh_shelf()

    def _toggle_focus(self) -> None:
        self._focus_running = not self._focus_running
        if self._focus_running:
            self._focus_timer.start()
        else:
            self._focus_timer.stop()
        self._update_focus_ui()

    def _reset_focus(self) -> None:
        self._focus_running = False
        self._focus_timer.stop()
        self._focus_secs = max(1, self._settings.pomodoro_minutes) * 60
        self._update_focus_ui()

    def _set_focus_mins(self, mins: int) -> None:
        self._focus_running = False
        self._focus_timer.stop()
        self._focus_secs = mins * 60
        self._update_focus_ui()

    def _tick_focus(self) -> None:
        if self._focus_secs > 0:
            self._focus_secs -= 1
            self._update_focus_ui()
        else:
            self._focus_running = False
            self._focus_timer.stop()
            self.show_toast("Focus complete! 🎉")
            self._update_focus_ui()

    def _update_focus_ui(self) -> None:
        m, s = divmod(max(0, self._focus_secs), 60)
        self.focus_time.setText(f"{m:02d}:{s:02d}")
        self.focus_toggle_btn.setText("Pause" if self._focus_running else "Start")
        self.focus_sub.setText("Focus active — crushing it!" if self._focus_running else "Ready when you are — Nimo is watching.")
        self._update_compact_text()

    def _on_pet(self, msg: str) -> None:
        self._settings.pet_count += 1
        self.db.save_settings(self._settings)
        self.show_toast(msg)
        self.petted.emit(msg)

    # ── Spring Expand / Collapse ──────────────────────────────────
    def _target_rect(self, expanded: bool) -> QRect:
        sw, _sh = win32.get_screen_size()
        w = self.EXPANDED_W if expanded else self.COMPACT_W
        h = self.EXPANDED_H if expanded else self.COMPACT_H
        x = (sw - w) // 2
        y = 0 if self._settings.island_style == "edge_notch" else self._settings.island_top_offset
        return QRect(x, y, w, h)

    def _set_geometry_immediate(self, expanded: bool) -> None:
        self._expanded = expanded
        self.compact_widget.setVisible(not expanded)
        self.expanded_widget.setVisible(expanded)
        self.setGeometry(self._target_rect(expanded))

    def _reposition_target(self, animated: bool = True) -> None:
        rect = self._target_rect(self._expanded)
        if not animated or not self._settings.enable_animations:
            self.setGeometry(rect)
            return
        self._geom_anim = QPropertyAnimation(self, b"geometry", self)
        dur = int((360 if self._expanded else 260) / max(0.5, self._settings.animation_speed))
        self._geom_anim.setDuration(dur)
        self._geom_anim.setStartValue(self.geometry())
        self._geom_anim.setEndValue(rect)
        curve = QEasingCurve(QEasingCurve.Type.OutBack if self._expanded else QEasingCurve.Type.OutCubic)
        if self._expanded:
            curve.setOvershoot(0.75)
        self._geom_anim.setEasingCurve(curve)
        self._geom_anim.start()

    def set_expanded(self, expand: bool) -> None:
        if self._expanded == expand:
            return
        self._expanded = expand
        self.glass.apply_style(radius=28.0 if expand else 24.0)
        self.compact_widget.setVisible(not expand)
        self.expanded_widget.setVisible(expand)
        self._reposition_target(animated=True)

    def _maybe_collapse(self) -> None:
        if not self._pinned_open and not self.underMouse():
            self.set_expanded(False)

    def _force_collapse(self) -> None:
        self._pinned_open = False
        self.set_expanded(False)

    def enterEvent(self, event) -> None:
        self._collapse_timer.stop()
        if self._settings.island_auto_expand_hover:
            self.set_expanded(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self._pinned_open:
            self._collapse_timer.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self._expanded:
            self._pinned_open = True
            self.set_expanded(True)
        super().mousePressEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.set_expanded(True)
            self._select_tab(3)

    def dropEvent(self, event) -> None:
        urls = event.mimeData().urls()
        count = 0
        for u in urls:
            path = u.toLocalFile()
            if path and os.path.exists(path):
                self.db.add_shelf_file(path)
                count += 1
        self.refresh_shelf()
        if count:
            self.show_toast(f"Stashed {count} file(s) ✨")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        win32.set_tool_window(int(self.winId()), no_activate=True)
