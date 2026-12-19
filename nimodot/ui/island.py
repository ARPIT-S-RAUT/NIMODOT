"""OLED Liquid Glass Dynamic Island / Concave Notch with vector icon strip & smooth transitions."""
from __future__ import annotations

import math
import os
import random
import time

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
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
from .controls import VectorIconButton, draw_vector_icon
from .glass import LiquidGlassPanel, build_pill_stylesheet


class MiniEqualizer(QWidget):
    """Crisp 4-bar animated equalizer."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(16, 14)
        self._bars = [0.35, 0.85, 0.50, 0.75]
        self._color = QColor("#FFFFFF")
        self._active = False
        self._timer = QTimer(self)
        self._timer.setInterval(110)
        self._timer.timeout.connect(self._step)
        self._timer.start()

    def set_state(self, active: bool, color_hex: str = "#FFFFFF") -> None:
        self._active = active
        self._color = QColor(color_hex)
        self.setVisible(active)

    def _step(self) -> None:
        if not self._active:
            return
        self._bars = [random.uniform(0.24, 1.0) for _ in range(4)]
        self.update()

    def paintEvent(self, _event) -> None:
        if not self._active:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._color)
        for i, v in enumerate(self._bars):
            bh = max(3.0, v * (self.height() - 2))
            p.drawRoundedRect(QRectF(i * 4.0 + 0.5, (self.height() - bh) / 2.0, 2.4, bh), 1.2, 1.2)


class AlbumArtTile(QWidget):
    """Minimalist rounded-square album art placeholder with crisp vector note."""

    def __init__(self, size: int = 58, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setBrush(QColor(22, 24, 30, 235))
        p.setPen(QPen(QColor(255, 255, 255, 24), 1.0))
        p.drawRoundedRect(r, 12, 12)
        icon_r = QRectF(r.center().x() - 12, r.center().y() - 12, 24, 24)
        draw_vector_icon(p, "music", icon_r, QColor(125, 132, 148), stroke=1.7)


class SeekBarVisual(QWidget):
    """Ultra-thin OpenPixel-style hairline playback/progress bar with vertical white playhead tick."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(14)
        self._progress = 0.0
        self._active = False
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_playing(self, playing: bool) -> None:
        self._active = playing
        if not playing:
            self._progress = 0.0
        self.update()

    def _tick(self) -> None:
        if self._active:
            self._progress = (self._progress + 0.008) % 1.0
            self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        cy = h / 2.0
        p.setPen(QPen(QColor(255, 255, 255, 48), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(2, cy), QPointF(w - 2, cy))
        px = 2 + (w - 4) * self._progress
        if self._progress > 0.005:
            p.setPen(QPen(QColor("#F4F6FA"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(2, cy), QPointF(px, cy))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(QRectF(px - 1.2, cy - 5.5, 2.4, 11.0), 1.2, 1.2)


class FpsSparkline(QWidget):
    """Smooth crisp frame-rate curve."""

    def __init__(self, color_hex: str = "#F472B6", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(34)
        self._values: list[float] = [60.0] * 26
        self._color = QColor(color_hex)

    def push(self, val: float, color_hex: str | None = None) -> None:
        self._values.append(val)
        if len(self._values) > 36:
            self._values = self._values[-36:]
        if color_hex:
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
            path.moveTo(x, y) if i == 0 else path.lineTo(x, y)
        p.setPen(QPen(self._color, 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)


class IslandContentWidget(QWidget):
    """Reusable OLED Notch / Dynamic Island content used in both IslandWindow AND Settings Live Preview."""

    open_settings_requested = Signal()
    collapse_requested = Signal()
    petted = Signal(str)

    def __init__(self, db: Database, monitor: SystemMonitorService, media: MediaService, is_preview: bool = False) -> None:
        super().__init__(None)
        self.db = db
        self.monitor = monitor
        self.media = media
        self.is_preview = is_preview
        self._settings = db.load_settings()
        self._expanded = False
        self._toast_text = ""
        self._focus_secs = self._settings.pomodoro_minutes * 60
        self._focus_running = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.glass = LiquidGlassPanel(
            self,
            radius=20.0,
            opacity=self._settings.glass_opacity,
            theme_id=self._settings.theme,
            enable_sheen=self._settings.enable_cursor_sheen,
            enable_specular=self._settings.enable_specular_border,
            notch_top=(self._settings.island_style == "edge_notch"),
        )
        outer.addWidget(self.glass)

        self._lay = QVBoxLayout(self.glass)
        self._lay.setContentsMargins(22, 4, 22, 6)
        self._lay.setSpacing(0)

        self._build_compact()
        self._build_expanded()
        self.set_expanded_ui(False)

        self._focus_timer = QTimer(self)
        self._focus_timer.setInterval(1000)
        self._focus_timer.timeout.connect(self._tick_focus)

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.setInterval(2400)
        self._toast_timer.timeout.connect(self._clear_toast)

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._update_compact_text)
        self._clock_timer.start()

    def _build_compact(self) -> None:
        self.compact_view = QWidget()
        r = QHBoxLayout(self.compact_view)
        r.setContentsMargins(2, 0, 2, 0)
        r.setSpacing(8)

        self.nimo_compact = NimoBotWidget(size=28)
        self.nimo_compact.petted.connect(self._on_pet)
        r.addWidget(self.nimo_compact)

        self.compact_title = QLabel("Nimo")
        self.compact_title.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.DemiBold))
        self.compact_title.setStyleSheet("color: #F2F4F8;")
        r.addWidget(self.compact_title, 1)

        self.mini_eq = MiniEqualizer()
        self.mini_eq.setVisible(False)
        r.addWidget(self.mini_eq)

        self.fps_chip = QLabel("144")
        self.fps_chip.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        self.fps_chip.setStyleSheet(
            "color: #C7CDD8; background: rgba(255,255,255,14); border: 1px solid rgba(255,255,255,22); "
            "border-radius: 7px; padding: 1px 6px;"
        )
        r.addWidget(self.fps_chip)

        self.compact_clock = QLabel("16:10")
        self.compact_clock.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.DemiBold))
        self.compact_clock.setStyleSheet("color: #F2F4F8;")
        r.addWidget(self.compact_clock)

        self._lay.addWidget(self.compact_view)

    def _build_expanded(self) -> None:
        self.expanded_view = QWidget()
        col = QVBoxLayout(self.expanded_view)
        col.setContentsMargins(4, 2, 4, 4)
        col.setSpacing(6)

        # Clean single-line monochrome vector icon strip (OpenPixel signature!)
        strip = QHBoxLayout()
        strip.setContentsMargins(2, 0, 2, 0)
        strip.setSpacing(4)
        strip.addStretch(1)

        self.tab_buttons: list[VectorIconButton] = []
        for idx, (icon_name, tip) in enumerate((
            ("music", "Media"),
            ("fps", "Gaming FPS"),
            ("focus", "Focus Timer"),
            ("shelf", "File Shelf"),
            ("system", "System"),
        )):
            btn = VectorIconButton(icon_name, size=26, icon_size=14, color="#FFFFFF", show_active_dot=True)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _c=False, i=idx: self._select_tab(i))
            self.tab_buttons.append(btn)
            strip.addWidget(btn)

        strip.addStretch(1)

        # Right side mini Nimo + Settings icon
        self.nimo_exp = NimoBotWidget(size=24)
        self.nimo_exp.petted.connect(self._on_pet)
        strip.addWidget(self.nimo_exp)

        btn_cfg = VectorIconButton("settings", size=24, icon_size=13, color="#D5DAE3", fill_bg="rgba(255,255,255,14)", radius=12)
        btn_cfg.setToolTip("Settings")
        btn_cfg.clicked.connect(self.open_settings_requested.emit)
        strip.addWidget(btn_cfg)

        if not self.is_preview:
            btn_up = VectorIconButton("chevron_up", size=24, icon_size=12, color="#D5DAE3")
            btn_up.setToolTip("Collapse")
            btn_up.clicked.connect(self.collapse_requested.emit)
            strip.addWidget(btn_up)

        col.addLayout(strip)

        # Thin subtle divider under icon strip
        div = QFrame()
        div.setFixedHeight(1)
        div.setStyleSheet("background: rgba(255,255,255,14);")
        col.addWidget(div)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._page_media())
        self.stack.addWidget(self._page_fps())
        self.stack.addWidget(self._page_focus())
        self.stack.addWidget(self._page_shelf())
        self.stack.addWidget(self._page_system())
        col.addWidget(self.stack, 1)

        self._lay.addWidget(self.expanded_view)
        self._select_tab(0)

    def _page_media(self) -> QWidget:
        w = QWidget()
        col = QVBoxLayout(w)
        col.setContentsMargins(6, 4, 6, 0)
        col.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(14)
        row.addWidget(AlbumArtTile(size=54))

        meta = QVBoxLayout()
        meta.setSpacing(2)
        self.m_title = QLabel("Nothing playing")
        self.m_title.setFont(QFont("Segoe UI Variable Text", 11, QFont.Weight.DemiBold))
        self.m_artist = QLabel("Play music or video")
        self.m_artist.setProperty("role", "muted")
        self.m_artist.setFont(QFont("Segoe UI Variable Text", 9))
        meta.addStretch(1)
        meta.addWidget(self.m_title)
        meta.addWidget(self.m_artist)
        meta.addStretch(1)
        row.addLayout(meta, 1)

        # Clean solid white monochrome transport controls
        ctrl = QHBoxLayout()
        ctrl.setSpacing(6)
        b_prev = VectorIconButton("prev", size=30, icon_size=14, color="#FFFFFF")
        b_prev.clicked.connect(self.media.prev_track)
        self.b_play = VectorIconButton("play", size=36, icon_size=16, color="#FFFFFF")
        self.b_play.clicked.connect(self.media.toggle_play_pause)
        b_next = VectorIconButton("next", size=30, icon_size=14, color="#FFFFFF")
        b_next.clicked.connect(self.media.next_track)
        for b in (b_prev, self.b_play, b_next):
            ctrl.addWidget(b)
        row.addLayout(ctrl)
        col.addLayout(row)

        # Minimal bottom seek bar + volume row
        self.seek_bar = SeekBarVisual()
        col.addWidget(self.seek_bar)

        bot = QHBoxLayout()
        bot.setSpacing(8)
        t0 = QLabel("0:00")
        t0.setProperty("role", "muted")
        t0.setFont(QFont("Consolas", 8))
        bot.addWidget(t0)
        bot.addStretch(1)
        self.b_mute = VectorIconButton("volume", size=20, icon_size=12, color="#B0B7C5")
        self.b_mute.clicked.connect(self.monitor.toggle_mute)
        bot.addWidget(self.b_mute)
        b_vd = VectorIconButton("minus", size=18, icon_size=10, color="#B0B7C5")
        b_vd.clicked.connect(lambda: self.monitor.step_volume(-4))
        bot.addWidget(b_vd)
        self.vol_lbl = QLabel("65%")
        self.vol_lbl.setProperty("role", "muted")
        self.vol_lbl.setFont(QFont("Segoe UI Variable Text", 8))
        bot.addWidget(self.vol_lbl)
        b_vu = VectorIconButton("plus", size=18, icon_size=10, color="#B0B7C5")
        b_vu.clicked.connect(lambda: self.monitor.step_volume(4))
        bot.addWidget(b_vu)
        bot.addStretch(1)
        t1 = QLabel("-0:00")
        t1.setProperty("role", "muted")
        t1.setFont(QFont("Consolas", 8))
        bot.addWidget(t1)
        col.addLayout(bot)
        return w

    def _page_fps(self) -> QWidget:
        w = QWidget()
        r = QHBoxLayout(w)
        r.setContentsMargins(6, 4, 6, 4)
        r.setSpacing(14)

        left = QVBoxLayout()
        left.setSpacing(1)
        tag = QLabel("FPS MONITOR")
        tag.setProperty("role", "accent")
        tag.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        self.fps_big = QLabel("144 FPS")
        self.fps_big.setFont(QFont("Segoe UI Variable Display", 20, QFont.Weight.Bold))
        self.fps_meta = QLabel("6.9 ms · DWM Hz")
        self.fps_meta.setProperty("role", "muted")
        self.fps_meta.setFont(QFont("Segoe UI Variable Text", 8))
        left.addStretch(1)
        left.addWidget(tag)
        left.addWidget(self.fps_big)
        left.addWidget(self.fps_meta)
        left.addStretch(1)
        r.addLayout(left)

        right = QVBoxLayout()
        self.fps_spark = FpsSparkline("#F472B6")
        right.addWidget(self.fps_spark)
        stats = QHBoxLayout()
        self.g_cpu = QLabel("CPU 0%")
        self.g_gpu = QLabel("GPU 0%")
        self.g_ram = QLabel("RAM 0%")
        for l in (self.g_cpu, self.g_gpu, self.g_ram):
            l.setProperty("role", "muted")
            l.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.DemiBold))
            stats.addWidget(l)
        right.addLayout(stats)
        r.addLayout(right, 1)
        return w

    def _page_focus(self) -> QWidget:
        w = QWidget()
        r = QHBoxLayout(w)
        r.setContentsMargins(8, 4, 8, 4)
        r.setSpacing(14)

        col = QVBoxLayout()
        tag = QLabel("FOCUS TIMER")
        tag.setProperty("role", "accent")
        tag.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        self.f_time = QLabel("25:00")
        self.f_time.setFont(QFont("Segoe UI Variable Display", 24, QFont.Weight.DemiBold))
        self.f_sub = QLabel("Stay in flow")
        self.f_sub.setProperty("role", "muted")
        self.f_sub.setFont(QFont("Segoe UI Variable Text", 8))
        col.addStretch(1)
        col.addWidget(tag)
        col.addWidget(self.f_time)
        col.addWidget(self.f_sub)
        col.addStretch(1)
        r.addLayout(col, 1)

        self.f_play = VectorIconButton("play", size=38, icon_size=15, color="#0B0D12", fill_bg="#F2F4F8", hover_bg="#FFFFFF", radius=19)
        self.f_play.clicked.connect(self._toggle_focus)
        r.addWidget(self.f_play)

        b_minus = VectorIconButton("minus", size=32, icon_size=13, color="#FFFFFF", fill_bg="rgba(255,255,255,16)", radius=16)
        b_minus.clicked.connect(lambda: self._adjust_focus(-300))
        b_plus = VectorIconButton("plus", size=32, icon_size=13, color="#FFFFFF", fill_bg="rgba(255,255,255,16)", radius=16)
        b_plus.clicked.connect(lambda: self._adjust_focus(300))
        r.addWidget(b_minus)
        r.addWidget(b_plus)
        return w

    def _page_shelf(self) -> QWidget:
        w = QWidget()
        col = QVBoxLayout(w)
        col.setContentsMargins(4, 2, 4, 2)
        col.setSpacing(6)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFixedHeight(66)
        inner = QWidget()
        self.shelf_row = QHBoxLayout(inner)
        self.shelf_row.setContentsMargins(2, 2, 2, 2)
        self.shelf_row.setSpacing(6)
        sc.setWidget(inner)
        col.addWidget(sc)
        bot = QHBoxLayout()
        hint = QLabel("Drop files onto the notch to stash")
        hint.setProperty("role", "muted")
        hint.setFont(QFont("Segoe UI Variable Text", 8))
        btn = QPushButton("Clear")
        btn.setStyleSheet("padding: 3px 10px; font-size: 10px;")
        btn.clicked.connect(self._clear_shelf)
        bot.addWidget(hint, 1)
        bot.addWidget(btn)
        col.addLayout(bot)
        self.refresh_shelf()
        return w

    def _page_system(self) -> QWidget:
        w = QWidget()
        r = QHBoxLayout(w)
        r.setContentsMargins(6, 4, 6, 4)
        r.setSpacing(10)

        def cell(title: str, col_hex: str):
            f = QFrame()
            f.setStyleSheet("background: rgba(255,255,255,10); border-radius: 12px; border: 1px solid rgba(255,255,255,16);")
            c = QVBoxLayout(f)
            c.setContentsMargins(12, 8, 12, 8)
            c.setSpacing(2)
            t = QLabel(title)
            t.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
            t.setStyleSheet(f"color: {col_hex};")
            v = QLabel("0%")
            v.setFont(QFont("Segoe UI Variable Display", 15, QFont.Weight.DemiBold))
            c.addWidget(t)
            c.addWidget(v)
            r.addWidget(f, 1)
            return v

        self.s_cpu = cell("CPU", "#F472B6")
        self.s_ram = cell("RAM", "#FBBF24")
        self.s_bat = cell("POWER", "#34D399")

        btns = QVBoxLayout()
        btns.setSpacing(4)
        bd = VectorIconButton("desktop", size=28, icon_size=14, color="#E5E7EB", fill_bg="rgba(255,255,255,14)", radius=9)
        bd.setToolTip("Show Desktop")
        bd.clicked.connect(lambda: win32.tap_key_combo(win32.VK_LWIN, win32.VK_D))
        bs = VectorIconButton("search", size=28, icon_size=14, color="#E5E7EB", fill_bg="rgba(255,255,255,14)", radius=9)
        bs.setToolTip("Search")
        bs.clicked.connect(lambda: win32.tap_key_combo(win32.VK_LWIN, win32.VK_S))
        btns.addWidget(bd)
        btns.addWidget(bs)
        r.addLayout(btns)
        return w

    def _select_tab(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        for i, btn in enumerate(self.tab_buttons):
            btn.set_active(i == idx)

    def set_expanded_ui(self, expanded: bool) -> None:
        self._expanded = expanded
        self.compact_view.setVisible(not expanded)
        self.expanded_view.setVisible(expanded)
        pad_x = 22 if self._settings.island_style == "edge_notch" else 14
        self._lay.setContentsMargins(pad_x, 4 if expanded else 3, pad_x, 8 if expanded else 4)
        self.glass.apply_style(
            radius=20.0 if expanded else 18.0,
            notch_top=(self._settings.island_style == "edge_notch"),
        )

    def apply_settings(self, s: AppSettings) -> None:
        self._settings = s
        self.setStyleSheet(build_pill_stylesheet(s.theme))
        self.glass.apply_style(
            theme_id=s.theme,
            opacity=s.glass_opacity,
            enable_sheen=s.enable_cursor_sheen,
            enable_specular=s.enable_specular_border,
            notch_top=(s.island_style == "edge_notch"),
        )
        pad_x = 22 if s.island_style == "edge_notch" else 14
        self._lay.setContentsMargins(pad_x, 4 if self._expanded else 3, pad_x, 8 if self._expanded else 4)
        self.nimo_compact.setVisible(s.companion_enabled)
        self.nimo_exp.setVisible(s.companion_enabled)
        for bot in (self.nimo_compact, self.nimo_exp):
            bot.apply_settings(s.theme, s.companion_mood, s.companion_sleeping, s.companion_follow_cursor, s.companion_react_music)
        self.compact_clock.setVisible(s.island_show_clock)
        self.fps_chip.setVisible(s.island_show_fps_pill)
        self._update_compact_text()

    def update_telemetry(self, snap: SystemTelemetry) -> None:
        t = get_theme(self._settings.theme)
        fps_i = int(round(snap.fps_estimate))
        self.fps_chip.setText(f"{fps_i}")
        self.fps_big.setText(f"{fps_i} FPS")
        self.fps_meta.setText(f"{snap.frame_time_ms:.1f} ms · {snap.fps_source}")
        self.fps_spark.push(snap.fps_estimate, t.accent_hex if t.category == "Gaming" else "#F472B6")
        self.g_cpu.setText(f"CPU {snap.cpu_percent:.0f}%")
        self.g_gpu.setText(f"GPU {snap.gpu_percent:.0f}%" if snap.gpu_percent is not None else f"{snap.refresh_hz}Hz")
        self.g_ram.setText(f"RAM {snap.ram_percent:.0f}%")
        self.s_cpu.setText(f"{snap.cpu_percent:.0f}%")
        self.s_ram.setText(f"{snap.ram_percent:.0f}%")
        self.s_bat.setText(f"{snap.battery_percent}%" if snap.has_battery else "AC")
        self.vol_lbl.setText("Muted" if snap.is_muted else f"{snap.volume_percent}%")
        self.b_mute.set_icon("mute" if snap.is_muted else "volume")

        is_gaming = self._settings.gaming_mode_auto and (snap.fullscreen_app or self._settings.companion_mood == "gaming")
        for bot in (self.nimo_compact, self.nimo_exp):
            bot.update_context(self.media.latest.is_playing, snap.cpu_percent, snap.is_charging and snap.has_battery, is_gaming)

    def update_media(self, m: MediaState) -> None:
        self.m_title.setText(m.title)
        self.m_artist.setText(m.artist)
        self.b_play.set_icon("pause" if m.is_playing else "play")
        self.seek_bar.set_playing(m.is_playing)
        self.mini_eq.set_state(m.is_playing and self._settings.island_show_visualizer, get_theme(self._settings.theme).accent_hex)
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
        elif self._focus_running:
            m, s = divmod(self._focus_secs, 60)
            self.compact_title.setText(f"{m:02d}:{s:02d}")
        elif self.media.latest.is_playing and self.media.latest.has_session:
            self.compact_title.setText(self.media.latest.title[:16])
        else:
            self.compact_title.setText("")

    def refresh_shelf(self) -> None:
        while self.shelf_row.count():
            it = self.shelf_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        items = self.db.get_shelf()
        if not items:
            lbl = QLabel("Empty shelf")
            lbl.setProperty("role", "muted")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.shelf_row.addWidget(lbl, 1)
            return
        for it in items:
            b = QPushButton(it.name[:14])
            b.setToolTip(it.path)
            b.clicked.connect(lambda _c=False, p=it.path: win32.launch_target(p))
            self.shelf_row.addWidget(b)
        self.shelf_row.addStretch(1)

    def _clear_shelf(self) -> None:
        self.db.clear_shelf()
        self.refresh_shelf()

    def _toggle_focus(self) -> None:
        self._focus_running = not self._focus_running
        self._focus_timer.start() if self._focus_running else self._focus_timer.stop()
        self.f_play.set_icon("pause" if self._focus_running else "play")
        self.f_sub.setText("Focus active" if self._focus_running else "Stay in flow")

    def _adjust_focus(self, delta: int) -> None:
        self._focus_secs = max(60, min(7200, self._focus_secs + delta))
        m, s = divmod(self._focus_secs, 60)
        self.f_time.setText(f"{m:02d}:{s:02d}")

    def _tick_focus(self) -> None:
        if self._focus_secs > 0:
            self._focus_secs -= 1
            m, s = divmod(self._focus_secs, 60)
            self.f_time.setText(f"{m:02d}:{s:02d}")
            self._update_compact_text()
        else:
            self._focus_running = False
            self._focus_timer.stop()
            self.f_play.set_icon("play")
            self.show_toast("Focus done!")

    def _on_pet(self, msg: str) -> None:
        self._settings.pet_count += 1
        self.db.save_settings(self._settings)
        self.show_toast(msg)
        self.petted.emit(msg)


class IslandWindow(QWidget):
    """Top-center floating/concave notch overlay — pixel-dead-center across all Windows DPI scales."""

    open_settings_requested = Signal()
    petted = Signal(str)

    COMPACT_NOTCH = (264, 38)
    COMPACT_PILL = (256, 38)
    EXPANDED_SIZE = (534, 174)

    def __init__(self, db: Database, monitor: SystemMonitorService, media: MediaService) -> None:
        super().__init__(None)
        self.db = db
        self.monitor = monitor
        self.media = media
        self._settings = db.load_settings()
        self._expanded = False
        self._pinned = False
        self._anim: QPropertyAnimation | None = None

        self.setWindowTitle("NIMODOT Island")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAcceptDrops(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.content = IslandContentWidget(db, monitor, media)
        self.content.open_settings_requested.connect(self.open_settings_requested.emit)
        self.content.collapse_requested.connect(self._force_collapse)
        self.content.petted.connect(self.petted.emit)
        lay.addWidget(self.content)

        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.setInterval(340)
        self._collapse_timer.timeout.connect(self._maybe_collapse)

        self.apply_settings(self._settings)
        self.setGeometry(self._target_rect(False))

    def _target_rect(self, expanded: bool) -> QRect:
        sx, sy, sw, _sh = win32.get_screen_geometry()
        if expanded:
            w, h = self.EXPANDED_SIZE
        elif self._settings.island_style == "edge_notch":
            w, h = self.COMPACT_NOTCH
        else:
            w, h = self.COMPACT_PILL
        x = sx + (sw - w) // 2
        y = sy if self._settings.island_style == "edge_notch" else sy + self._settings.island_top_offset
        return QRect(x, y, w, h)

    def apply_settings(self, s: AppSettings) -> None:
        self._settings = s
        self.setVisible(s.island_enabled)
        self.content.apply_settings(s)
        self.setGeometry(self._target_rect(self._expanded))

    def update_telemetry(self, snap: SystemTelemetry) -> None:
        self.content.update_telemetry(snap)

    def update_media(self, m: MediaState) -> None:
        self.content.update_media(m)

    def refresh_shelf(self) -> None:
        self.content.refresh_shelf()

    def show_toast(self, msg: str) -> None:
        self.content.show_toast(msg)

    def set_expanded(self, expand: bool) -> None:
        if self._expanded == expand:
            return
        self._expanded = expand
        self.content.set_expanded_ui(expand)
        target = self._target_rect(expand)
        if not self._settings.enable_animations:
            self.setGeometry(target)
            return
        self._anim = QPropertyAnimation(self, b"geometry", self)
        self._anim.setDuration(300 if expand else 220)
        self._anim.setStartValue(self.geometry())
        self._anim.setEndValue(target)
        curve = QEasingCurve(QEasingCurve.Type.OutBack if expand else QEasingCurve.Type.OutCubic)
        if expand:
            curve.setOvershoot(0.55)
        self._anim.setEasingCurve(curve)
        self._anim.start()

    def _maybe_collapse(self) -> None:
        if not self._pinned and not self.underMouse():
            self.set_expanded(False)

    def _force_collapse(self) -> None:
        self._pinned = False
        self.set_expanded(False)

    def enterEvent(self, e) -> None:
        self._collapse_timer.stop()
        if self._settings.island_auto_expand_hover:
            self.set_expanded(True)
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        if not self._pinned:
            self._collapse_timer.start()
        super().leaveEvent(e)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and not self._expanded:
            self._pinned = True
            self.set_expanded(True)
        super().mousePressEvent(e)

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.set_expanded(True)
            self.content._select_tab(3)

    def dropEvent(self, e) -> None:
        count = 0
        for u in e.mimeData().urls():
            path = u.toLocalFile()
            if path and os.path.exists(path):
                self.db.add_shelf_file(path)
                count += 1
        self.refresh_shelf()
        if count:
            self.show_toast(f"Stashed {count}")

    def showEvent(self, e) -> None:
        super().showEvent(e)
        win32.set_tool_window(int(self.winId()), no_activate=True)
        self.setGeometry(self._target_rect(self._expanded))
