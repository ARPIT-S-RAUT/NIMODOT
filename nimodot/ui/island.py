"""OLED Liquid Glass Dynamic Island / Notch with REAL GSMTC album art, cover glow, 5 visualizer themes, Capture (no OBS), Discord & FPS toggle."""
from __future__ import annotations

import math
import os
import random
import time
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.database import Database
from ..core.models import AppSettings, MediaState, SystemTelemetry
from ..core.themes import get_theme
from ..services import win32
from ..services.clipboard_svc import ClipboardHistoryService
from ..services.discord_svc import DiscordService, DiscordState
from ..services.media import MediaService
from ..services.monitor import SystemMonitorService
from ..services.privacy import get_privacy_status
from ..services.wallpaper import apply_static_wallpaper
from .companion import NimoBotWidget
from .controls import ToggleSwitch, VectorIconButton, draw_vector_icon
from .glass import LiquidGlassPanel, build_pill_stylesheet

NOTCH_EXPANDED_SIZES: dict[str, tuple[int, int]] = {
    "compact": (540, 212),
    "standard": (636, 222),
    "wide": (732, 228),
}


class ElidedLabel(QLabel):
    """Single-line label that ALWAYS elides with '…' and never widens its parent window."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._full_text = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)

    def setText(self, text: str) -> None:  # type: ignore[override]
        self._full_text = text or ""
        self._refresh()

    def text(self) -> str:  # type: ignore[override]
        return self._full_text

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._refresh()

    def _refresh(self) -> None:
        w = max(8, self.width() - 2)
        fm = QFontMetrics(self.font())
        elided = fm.elidedText(self._full_text, Qt.TextElideMode.ElideRight, w)
        super().setText(elided)


class PrivacyDots(QWidget):
    """iOS/Notchify-style live green (camera) & orange (mic) privacy indicator dots."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(20, 12)
        self._mic = False
        self._cam = False
        self.setVisible(False)

    def set_status(self, mic: bool, cam: bool, show: bool = True) -> None:
        self._mic = mic
        self._cam = cam
        active = show and (mic or cam)
        self.setVisible(active)
        if active:
            tips = []
            if cam:
                tips.append("Camera in use")
            if mic:
                tips.append("Microphone in use")
            self.setToolTip(" · ".join(tips))
            w = 10 if (mic ^ cam) else 20
            self.setFixedWidth(w)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        x = 5.0
        cy = self.height() / 2.0
        if self._cam:
            p.setBrush(QColor("#22C55E"))
            p.drawEllipse(QPointF(x, cy), 3.3, 3.3)
            x += 10.0
        if self._mic:
            p.setBrush(QColor("#F97316"))
            p.drawEllipse(QPointF(x, cy), 3.3, 3.3)


class PageDotsBar(QWidget):
    """Venu-inspired minimal pagination dots indicating the active notch slide."""

    def __init__(self, count: int = 9, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._count = count
        self._active = 0
        self.setFixedHeight(8)

        self._dots_light = False

    def set_light_mode(self, is_light: bool) -> None:
        self._dots_light = is_light
        self.update()

    def set_active(self, idx: int) -> None:
        self._active = idx
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        gap = 8.0
        total_w = (self._count - 1) * gap
        sx = (self.width() - total_w) / 2.0
        cy = self.height() / 2.0
        base = (15, 23, 42) if self._dots_light else (255, 255, 255)
        for i in range(self._count):
            active = i == self._active
            r = 2.6 if active else 1.8
            p.setBrush(QColor(*base, 235 if active else 75))
            p.drawEllipse(QPointF(sx + i * gap, cy), r, r)

VIZ_THEMES = ("bars", "wave", "mirror", "dots", "orbit")
VIZ_LABELS = {
    "bars": "Bars",
    "wave": "Wave",
    "mirror": "Mirror",
    "dots": "Dots",
    "orbit": "Orbit",
}


def default_capture_dir() -> Path:
    return Path.home() / "Videos" / "Captures"


def _fmt_time(sec: float) -> str:
    sec = max(0, int(sec))
    m, s = divmod(sec, 60)
    return f"{m}:{s:02d}"


class MusicVisualizer(QWidget):
    """5 selectable animated music visualizer themes (bars, wave, mirror, dots, orbit)."""

    def __init__(self, width: int = 26, height: int = 16, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(width, height)
        self._bars = [0.35, 0.85, 0.50, 0.90, 0.42]
        self._targets = [0.35, 0.85, 0.50, 0.90, 0.42]
        self._phase = 0.0
        self._theme = "bars"
        self._color = QColor("#FFFFFF")
        self._active = False
        self._tick_n = 0
        self._timer = QTimer(self)
        self._timer.setInterval(33)  # Smooth 30 FPS interpolated bars
        self._timer.timeout.connect(self._step)
        self._timer.start()

    def set_state(self, active: bool, color_hex: str = "#FFFFFF", theme: str = "bars") -> None:
        self._active = active
        c = QColor(color_hex)
        self._color = c if c.isValid() else QColor("#FFFFFF")
        self._theme = theme if theme in VIZ_THEMES else "bars"
        self.setVisible(active)
        self.update()

    def _step(self) -> None:
        if not self._active:
            return
        self._phase += 0.22
        self._tick_n += 1
        if self._tick_n % 4 == 0:
            self._targets = [random.uniform(0.20, 1.0) for _ in range(5)]
        self._bars = [b + (t - b) * 0.28 for b, t in zip(self._bars, self._targets)]
        self.update()

    def paintEvent(self, _e) -> None:
        if not self._active:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        cy = h / 2.0

        if self._theme == "bars":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._color)
            n = 5
            step = w / n
            bw = max(2.2, step * 0.58)
            for i, v in enumerate(self._bars):
                bh = max(3.0, v * (h - 2))
                p.drawRoundedRect(QRectF(i * step + (step - bw) / 2, h - bh - 1, bw, bh), bw / 2, bw / 2)

        elif self._theme == "mirror":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._color)
            n = 5
            step = w / n
            bw = max(2.2, step * 0.58)
            for i, v in enumerate(self._bars):
                bh = max(3.0, v * (h - 2))
                p.drawRoundedRect(QRectF(i * step + (step - bw) / 2, cy - bh / 2, bw, bh), bw / 2, bw / 2)

        elif self._theme == "wave":
            path = QPainterPath()
            for i in range(int(w)):
                x = float(i)
                y = cy + math.sin(i * 0.42 + self._phase) * (h * 0.34)
                path.moveTo(x, y) if i == 0 else path.lineTo(x, y)
            p.setPen(QPen(self._color, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(path)

        elif self._theme == "dots":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._color)
            n = 5
            step = w / n
            for i in range(n):
                y = cy + math.sin(self._phase + i * 0.9) * (h * 0.28)
                r = 2.0 + 0.9 * (0.5 + 0.5 * math.sin(self._phase + i * 0.9))
                p.drawEllipse(QPointF(i * step + step / 2, y), r, r)

        elif self._theme == "orbit":
            cx = w / 2.0
            rad_max = min(w, h) * 0.44
            for i in range(3):
                r = max(2.0, ((self._phase * 0.4 + i / 3.0) % 1.0) * rad_max)
                alpha = int((1.0 - (r / rad_max)) * 230)
                c = QColor(self._color.red(), self._color.green(), self._color.blue(), max(30, alpha))
                p.setPen(QPen(c, 1.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(cx, cy), r, r)


class AlbumArtTile(QWidget):
    """Crisp rounded album cover art widget (falls back to minimal monochrome note icon)."""

    def __init__(self, size: int = 56, radius: float = 12.0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._radius = radius
        self._pixmap: QPixmap | None = None
        self._glow = QColor("#FFFFFF")

    def set_cover(self, path: str, glow_hex: str = "") -> None:
        if path and Path(path).exists():
            pm = QPixmap(path)
            self._pixmap = pm if not pm.isNull() else None
        else:
            self._pixmap = None
        if glow_hex:
            c = QColor(glow_hex)
            if c.isValid():
                self._glow = c
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(r, self._radius, self._radius)

        if self._pixmap and not self._pixmap.isNull():
            p.save()
            p.setClipPath(clip)
            scaled = self._pixmap.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = (scaled.width() - self.width()) // 2
            sy = (scaled.height() - self.height()) // 2
            p.drawPixmap(0, 0, scaled, max(0, sx), max(0, sy), self.width(), self.height())
            p.restore()
            p.setPen(QPen(QColor(255, 255, 255, 48), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(clip)
        else:
            p.setBrush(QColor(22, 24, 30, 235))
            p.setPen(QPen(QColor(255, 255, 255, 24), 1.0))
            p.drawPath(clip)
            icon_s = max(12.0, min(r.width(), r.height()) * 0.44)
            draw_vector_icon(p, "music", QRectF(r.center().x() - icon_s / 2, r.center().y() - icon_s / 2, icon_s, icon_s), QColor(135, 142, 158), stroke=1.6)


class SeekBarVisual(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(14)
        self._progress = 0.0
        self._color = QColor("#F4F6FA")
        self._is_light = False

    def set_light_mode(self, is_light: bool) -> None:
        self._is_light = is_light
        self.update()

    def set_progress(self, pos_s: float, dur_s: float, color_hex: str = "") -> None:
        self._progress = max(0.0, min(1.0, pos_s / dur_s)) if dur_s > 0 else 0.0
        if color_hex:
            c = QColor(color_hex)
            if c.isValid():
                self._color = c
        else:
            self._color = QColor("#F4F6FA")
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        cy = h / 2.0
        track_col = QColor(0, 0, 0, 42) if self._is_light else QColor(255, 255, 255, 48)
        thumb_col = QColor("#0F172A") if self._is_light else QColor("#FFFFFF")
        p.setPen(QPen(track_col, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(2, cy), QPointF(w - 2, cy))
        px = 2 + (w - 4) * self._progress
        if self._progress > 0.005:
            p.setPen(QPen(self._color, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(2, cy), QPointF(px, cy))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(thumb_col)
        p.drawRoundedRect(QRectF(px - 1.2, cy - 5.5, 2.4, 11.0), 1.2, 1.2)


class FpsSparkline(QWidget):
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

    def paintEvent(self, _e) -> None:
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
    open_settings_requested = Signal()
    collapse_requested = Signal()
    settings_changed = Signal(object)
    petted = Signal(str)

    def __init__(
        self,
        db: Database,
        monitor: SystemMonitorService,
        media: MediaService,
        discord: DiscordService | None = None,
        clipboard: ClipboardHistoryService | None = None,
        is_preview: bool = False,
    ) -> None:
        super().__init__(None)
        self.db = db
        self.monitor = monitor
        self.media = media
        self.discord = discord
        self.clipboard = clipboard
        self.is_preview = is_preview
        self._settings = db.load_settings()
        self._expanded = False
        self._toast_text = ""
        self._focus_secs = self._settings.pomodoro_minutes * 60
        self._focus_running = False
        self._discord_state = DiscordState()
        self._last_media = MediaState()
        self._last_privacy = {"mic_active": False, "cam_active": False}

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
        self._toast_timer.setInterval(2600)
        self._toast_timer.timeout.connect(self._clear_toast)

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._update_compact_text)
        self._clock_timer.start()

        if not self.is_preview:
            self._priv_timer = QTimer(self)
            self._priv_timer.setInterval(2600)
            self._priv_timer.timeout.connect(self._poll_privacy)
            self._priv_timer.start()

        if self.clipboard is not None:
            self.clipboard.changed.connect(self._refresh_clipboard)

    def _build_compact(self) -> None:
        self.compact_view = QWidget()
        r = QHBoxLayout(self.compact_view)
        r.setContentsMargins(2, 0, 2, 0)
        r.setSpacing(7)

        self.nimo_compact = NimoBotWidget(size=28)
        self.nimo_compact.petted.connect(self._on_pet)
        r.addWidget(self.nimo_compact)

        # Tiny real album cover shown in compact pill when media plays!
        self.compact_cover = AlbumArtTile(size=22, radius=6.0)
        self.compact_cover.setVisible(False)
        r.addWidget(self.compact_cover)

        self.compact_title = ElidedLabel("")
        self.compact_title.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.DemiBold))
        self.compact_title.setStyleSheet("color: #F2F4F8;")
        r.addWidget(self.compact_title, 1)

        self.mini_viz = MusicVisualizer(width=24, height=16)
        self.mini_viz.setVisible(False)
        r.addWidget(self.mini_viz)

        self.privacy_dots = PrivacyDots()
        r.addWidget(self.privacy_dots)

        self.fps_chip = QLabel("144")
        self.fps_chip.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        self.fps_chip.setStyleSheet(
            "color: #C7CDD8; background: rgba(255,255,255,14); border: 1px solid rgba(255,255,255,22); "
            "border-radius: 7px; padding: 1px 6px;"
        )
        self.fps_chip.setVisible(self._settings.island_show_fps_pill)
        r.addWidget(self.fps_chip)

        self.compact_clock = QLabel("16:10")
        self.compact_clock.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.DemiBold))
        self.compact_clock.setStyleSheet("color: #F2F4F8;")
        r.addWidget(self.compact_clock)
        self._lay.addWidget(self.compact_view)

    def _build_expanded(self) -> None:
        self.expanded_view = QWidget()
        self.expanded_view.setMinimumWidth(0)
        self.expanded_view.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        col = QVBoxLayout(self.expanded_view)
        col.setContentsMargins(4, 2, 4, 4)
        col.setSpacing(6)

        strip = QHBoxLayout()
        strip.setContentsMargins(2, 0, 2, 0)
        strip.setSpacing(4)
        strip.addStretch(1)

        self.tab_buttons: list[VectorIconButton] = []
        for idx, (icon_name, tip) in enumerate((
            ("music", "Media Player"),
            ("wallpaper", "Volume & Wallpapers"),
            ("clipboard", "Clipboard History"),
            ("camera", "Screenshot & Recording"),
            ("discord", "Discord Voice"),
            ("fps", "Gaming FPS Monitor"),
            ("focus", "Focus Timer"),
            ("shelf", "File Shelf"),
            ("system", "System Stats"),
        )):
            btn = VectorIconButton(icon_name, size=30, icon_size=16, color="#FFFFFF", show_active_dot=True)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _c=False, i=idx: self._select_tab(i))
            self.tab_buttons.append(btn)
            strip.addWidget(btn)

        strip.addStretch(1)

        self.nimo_exp = NimoBotWidget(size=28)
        self.nimo_exp.petted.connect(self._on_pet)
        strip.addWidget(self.nimo_exp)

        self.btn_cfg = VectorIconButton("settings", size=28, icon_size=15, color="#D5DAE3", fill_bg="rgba(255,255,255,14)", radius=14)
        self.btn_cfg.setToolTip("Settings")
        self.btn_cfg.clicked.connect(self.open_settings_requested.emit)
        strip.addWidget(self.btn_cfg)

        self.btn_up = None
        if not self.is_preview:
            self.btn_up = VectorIconButton("chevron_up", size=26, icon_size=14, color="#D5DAE3")
            self.btn_up.setToolTip("Collapse")
            self.btn_up.clicked.connect(self.collapse_requested.emit)
            strip.addWidget(self.btn_up)

        col.addLayout(strip)

        div = QFrame()
        div.setFixedHeight(1)
        div.setStyleSheet("background: rgba(255,255,255,14);")
        col.addWidget(div)

        self.stack = QStackedWidget()
        self.stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.stack.setMinimumWidth(0)
        self.stack.addWidget(self._page_media())
        self.stack.addWidget(self._page_quick_controls())
        self.stack.addWidget(self._page_clipboard())
        self.stack.addWidget(self._page_capture())
        self.stack.addWidget(self._page_discord())
        self.stack.addWidget(self._page_fps())
        self.stack.addWidget(self._page_focus())
        self.stack.addWidget(self._page_shelf())
        self.stack.addWidget(self._page_system())
        col.addWidget(self.stack, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(6, 0, 6, 0)
        self.page_dots = PageDotsBar(count=9)
        self.shortcut_hint = QLabel("Scroll switch · Esc close")
        self.shortcut_hint.setProperty("role", "muted")
        self.shortcut_hint.setFont(QFont("Segoe UI Variable Text", 7))
        self.shortcut_hint.setVisible(self._settings.island_show_shortcuts_hint)
        footer.addStretch(1)
        footer.addWidget(self.page_dots)
        footer.addSpacing(10)
        footer.addWidget(self.shortcut_hint)
        footer.addStretch(1)
        col.addLayout(footer)

        self._lay.addWidget(self.expanded_view)
        self._select_tab(0)

    def _page_media(self) -> QWidget:
        w = QWidget()
        col = QVBoxLayout(w)
        col.setContentsMargins(6, 4, 6, 0)
        col.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(14)

        self.exp_cover = AlbumArtTile(size=70, radius=14.0)
        row.addWidget(self.exp_cover)

        meta = QVBoxLayout()
        meta.setSpacing(3)
        src_row = QHBoxLayout()
        self.m_source = QLabel("MEDIA")
        self.m_source.setProperty("role", "accent")
        self.m_source.setFont(QFont("Segoe UI Variable Text", 7, QFont.Weight.Bold))
        src_row.addWidget(self.m_source)
        src_row.addStretch(1)
        self.exp_viz = MusicVisualizer(width=28, height=14)
        self.exp_viz.setVisible(False)
        src_row.addWidget(self.exp_viz)
        meta.addLayout(src_row)

        self.m_title = ElidedLabel("Nothing playing")
        self.m_title.setFont(QFont("Segoe UI Variable Display", 12, QFont.Weight.Bold))
        self.m_artist = ElidedLabel("Play Spotify, YouTube or any media app")
        self.m_artist.setProperty("role", "accent")
        self.m_artist.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.DemiBold))
        meta.addWidget(self.m_title)
        meta.addWidget(self.m_artist)
        row.addLayout(meta, 1)

        ctrl = QHBoxLayout()
        ctrl.setSpacing(6)
        self.b_prev = VectorIconButton("prev", size=30, icon_size=14, color="#FFFFFF")
        self.b_prev.clicked.connect(self.media.prev_track)
        ctrl.addWidget(self.b_prev)
        self.b_play = VectorIconButton("play", size=44, icon_size=19, color="#0B0D12", fill_bg="#F2F4F8", hover_bg="#FFFFFF", radius=22)
        self.b_play.clicked.connect(self.media.toggle_play_pause)
        ctrl.addWidget(self.b_play)
        self.b_next = VectorIconButton("next", size=30, icon_size=14, color="#FFFFFF")
        self.b_next.clicked.connect(self.media.next_track)
        ctrl.addWidget(self.b_next)
        row.addLayout(ctrl)
        col.addLayout(row)

        self.seek_bar = SeekBarVisual()
        col.addWidget(self.seek_bar)

        bot = QHBoxLayout()
        self.t_pos = QLabel("0:00"); self.t_pos.setProperty("role", "muted"); self.t_pos.setFont(QFont("Consolas", 8))
        bot.addWidget(self.t_pos)
        bot.addStretch(1)
        self.b_mute = VectorIconButton("volume", size=20, icon_size=13, color="#B0B7C5")
        self.b_mute.clicked.connect(self.monitor.toggle_mute)
        bot.addWidget(self.b_mute)
        self.b_vd = VectorIconButton("minus", size=18, icon_size=11, color="#B0B7C5")
        self.b_vd.clicked.connect(lambda: self.monitor.step_volume(-4))
        bot.addWidget(self.b_vd)
        self.vol_lbl = QLabel("58%"); self.vol_lbl.setProperty("role", "muted"); self.vol_lbl.setFont(QFont("Segoe UI Variable Text", 8))
        bot.addWidget(self.vol_lbl)
        self.b_vu = VectorIconButton("plus", size=18, icon_size=11, color="#B0B7C5")
        self.b_vu.clicked.connect(lambda: self.monitor.step_volume(4))
        bot.addWidget(self.b_vu)
        bot.addStretch(1)

        # Quick visualizer theme cycle pill right inside Media tab!
        self.b_viz_cycle = QPushButton(VIZ_LABELS.get(self._settings.visualizer_theme, "Bars"))
        self.b_viz_cycle.setToolTip("Cycle music visualizer theme (Bars / Wave / Mirror / Dots / Orbit)")
        self.b_viz_cycle.setStyleSheet("padding: 1px 8px; font-size: 9px; border-radius: 8px;")
        self.b_viz_cycle.clicked.connect(self._cycle_viz_theme)
        bot.addWidget(self.b_viz_cycle)
        bot.addSpacing(6)

        self.t_rem = QLabel("-0:00"); self.t_rem.setProperty("role", "muted"); self.t_rem.setFont(QFont("Consolas", 8))
        bot.addWidget(self.t_rem)
        col.addLayout(bot)
        return w

    def _wallpaper_dirs(self) -> tuple[Path | None, Path | None]:
        import sys
        roots = []
        if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
            roots.append(Path(sys._MEIPASS) / "assets" / "wallpapers")
        roots.append(Path(__file__).resolve().parent.parent.parent / "assets" / "wallpapers")
        for r in roots:
            if r.exists():
                return r, r / "thumbs"
        return None, None

    def _apply_static_wp(self, path: str) -> None:
        ok, msg = apply_static_wallpaper(path)
        if ok:
            # Disable video wallpaper so the selected static wallpaper shows immediately
            if self._settings.live_wallpaper_enabled:
                self._settings.live_wallpaper_enabled = False
                self.db.save_settings(self._settings)
                self.settings_changed.emit(self._settings)
            self.show_toast("Wallpaper updated!")
        else:
            self.show_toast(msg[:22])

    def _choose_custom_static_wp(self) -> None:
        p, _ = QFileDialog.getOpenFileName(
            self, "Choose Desktop Wallpaper", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp)"
        )
        if p:
            self._apply_static_wp(p)

    def _page_quick_controls(self) -> QWidget:
        """Wallpaper Slide Reference: real Windows Master Volume card + 16-wallpaper 1-click scroll strip."""
        w = QWidget()
        col = QVBoxLayout(w)
        col.setContentsMargins(6, 2, 6, 0)
        col.setSpacing(6)

        # Card 1: Real Windows Master Volume slider
        vc = QFrame()
        vc.setObjectName("QcVolCard")
        vc.setStyleSheet("QFrame#QcVolCard { background: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,16); border-radius: 12px; }")
        vr = QHBoxLayout(vc)
        vr.setContentsMargins(10, 6, 10, 6)
        vr.setSpacing(8)
        vi = VectorIconButton("volume", size=20, icon_size=14, color="#E5E7EB")
        vi.clicked.connect(self.monitor.toggle_mute)
        vlbl = QLabel("Volume")
        vlbl.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.DemiBold))
        vlbl.setStyleSheet("border: none; background: transparent;")
        self.qc_vol_sl = QSlider(Qt.Orientation.Horizontal)
        self.qc_vol_sl.setRange(0, 100)
        cur_v = int(getattr(getattr(self.monitor, "latest", None), "volume_percent", 58))
        self.qc_vol_sl.setValue(cur_v)
        self.qc_vol_sl.valueChanged.connect(self._on_qc_vol_changed)
        self.qc_vol_lbl = QLabel(f"{cur_v}%")
        self.qc_vol_lbl.setFixedWidth(34)
        self.qc_vol_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.qc_vol_lbl.setProperty("role", "muted")
        self.qc_vol_lbl.setFont(QFont("Consolas", 8))
        self.qc_vol_lbl.setStyleSheet("border: none; background: transparent;")
        vr.addWidget(vi)
        vr.addWidget(vlbl)
        vr.addWidget(self.qc_vol_sl, 1)
        vr.addWidget(self.qc_vol_lbl)
        col.addWidget(vc)

        # Card 2: Horizontal scroll of 16 static wallpapers (single click applies!)
        wc = QFrame()
        wc.setObjectName("QcWpCard")
        wc.setStyleSheet("QFrame#QcWpCard { background: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,16); border-radius: 12px; }")
        wcl = QVBoxLayout(wc)
        wcl.setContentsMargins(10, 6, 10, 6)
        wcl.setSpacing(4)

        hdr = QHBoxLayout()
        ht = QLabel("Wallpaper")
        ht.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.DemiBold))
        ht.setStyleSheet("border: none; background: transparent;")
        b_choose = QPushButton("Choose image...")
        b_choose.setCursor(Qt.CursorShape.PointingHandCursor)
        b_choose.setStyleSheet("padding: 1px 8px; font-size: 9px; border-radius: 7px;")
        b_choose.clicked.connect(self._choose_custom_static_wp)
        hdr.addWidget(ht)
        hdr.addStretch(1)
        hdr.addWidget(b_choose)
        wcl.addLayout(hdr)

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFixedHeight(58)
        sc.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollBar:horizontal { height: 3px; background: transparent; }"
            "QScrollBar::handle:horizontal { background: rgba(255,255,255,75); border-radius: 1px; }"
            "QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }"
        )
        strip_w = QWidget()
        strip_w.setStyleSheet("background: transparent;")
        slay = QHBoxLayout(strip_w)
        slay.setContentsMargins(0, 0, 0, 2)
        slay.setSpacing(6)

        wp_dir, th_dir = self._wallpaper_dirs()
        files = sorted(wp_dir.glob("*.jpg")) if wp_dir else []
        if not files:
            empty = QLabel("No wallpapers found in assets/wallpapers")
            empty.setProperty("role", "muted")
            slay.addWidget(empty)
        else:
            for fp in files:
                tp = (th_dir / fp.name) if (th_dir and (th_dir / fp.name).exists()) else fp
                btn = QPushButton()
                btn.setFixedSize(82, 46)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setToolTip(f"Click to apply {fp.stem}")
                pm = QPixmap(str(tp))
                if not pm.isNull():
                    from PySide6.QtGui import QIcon
                    btn.setIcon(QIcon(pm))
                    btn.setIconSize(btn.size())
                btn.setStyleSheet(
                    "QPushButton { padding: 0; border-radius: 7px; border: 1px solid rgba(255,255,255,34); background: #0B0D12; }"
                    "QPushButton:hover { border: 1.5px solid #FFFFFF; }"
                )
                btn.clicked.connect(lambda _c=False, p=str(fp): self._apply_static_wp(p))
                slay.addWidget(btn)
        slay.addStretch(1)
        sc.viewport().setStyleSheet("background: transparent;")
        sc.setWidget(strip_w)
        wcl.addWidget(sc)
        col.addWidget(wc, 1)
        return w

    def _on_qc_vol_changed(self, v: int) -> None:
        self.qc_vol_lbl.setText(f"{v}%")
        if hasattr(self.monitor, "set_volume"):
            self.monitor.set_volume(v)

    def _page_clipboard(self) -> QWidget:
        """NotchPixel-inspired clipboard history with pinned snippets & 1-click re-copy."""
        w = QWidget()
        col = QVBoxLayout(w)
        col.setContentsMargins(6, 2, 6, 2)
        col.setSpacing(5)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFixedHeight(90)
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        self.clip_lay = QVBoxLayout(inner)
        self.clip_lay.setContentsMargins(2, 2, 2, 2)
        self.clip_lay.setSpacing(4)
        sc.viewport().setStyleSheet("background: transparent;")
        sc.setWidget(inner)
        col.addWidget(sc)

        bot = QHBoxLayout()
        hint = QLabel("Click item to copy · Pin to keep on top")
        hint.setProperty("role", "muted")
        hint.setFont(QFont("Segoe UI Variable Text", 8))
        btn_clr = QPushButton("Clear")
        btn_clr.setStyleSheet("padding: 2px 10px; font-size: 9.5px; border-radius: 8px;")
        btn_clr.clicked.connect(lambda: self.clipboard and self.clipboard.clear_unpinned())
        bot.addWidget(hint, 1)
        bot.addWidget(btn_clr)
        col.addLayout(bot)
        self._refresh_clipboard()
        return w

    def _refresh_clipboard(self) -> None:
        if not hasattr(self, "clip_lay"):
            return
        while self.clip_lay.count():
            it = self.clip_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        items = self.clipboard.items() if self.clipboard else []
        if not items:
            lbl = QLabel("Copy any text — it shows up here!")
            lbl.setProperty("role", "muted")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.clip_lay.addWidget(lbl, 1)
            return
        for ci in items[:8]:
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(2, 0, 2, 0)
            rl.setSpacing(4)
            txt = ci.text.replace("\n", " ").replace("\r", "")
            b_copy = QPushButton(txt[:48] + ("…" if len(txt) > 48 else ""))
            b_copy.setToolTip(ci.text)
            b_copy.setStyleSheet(
                "text-align: left; padding: 3px 8px; font-size: 9.5px; border-radius: 8px; "
                f"background: rgba(255,255,255,{24 if ci.pinned else 10});"
            )
            b_copy.clicked.connect(lambda _c=False, t=ci.text: (self.clipboard and self.clipboard.copy_text(t), self.show_toast("Copied!")))
            b_pin = VectorIconButton("pin", size=22, icon_size=12, color="#FBBF24" if ci.pinned else "#94A3B8", radius=6)
            b_pin.setToolTip("Unpin" if ci.pinned else "Pin snippet")
            b_pin.clicked.connect(lambda _c=False, t=ci.text: self.clipboard and self.clipboard.toggle_pin(t))
            rl.addWidget(b_copy, 1)
            rl.addWidget(b_pin)
            self.clip_lay.addWidget(row)
        self.clip_lay.addStretch(1)

    def _poll_privacy(self) -> None:
        st = get_privacy_status()
        self._last_privacy = st
        if hasattr(self, "privacy_dots"):
            self.privacy_dots.set_status(
                bool(st.get("mic_active")),
                bool(st.get("cam_active")),
                self._settings.island_show_privacy_dots,
            )

    def _page_capture(self) -> QWidget:
        """NotchPixel Ref 2: Screenshot/Snip/Record row + 2x3 quick app grid."""
        w = QWidget()
        col = QVBoxLayout(w)
        col.setContentsMargins(6, 2, 6, 0)
        col.setSpacing(6)

        btns = QHBoxLayout()
        btns.setSpacing(6)
        b_shot = QPushButton("Screenshot")
        b_shot.setFixedHeight(30)
        b_shot.setCursor(Qt.CursorShape.PointingHandCursor)
        b_shot.setStyleSheet("background: #F2F4F8; color: #0B0D12; border-radius: 9px; font-weight: 700; font-size: 10px; border: none;")
        b_shot.clicked.connect(self._take_screenshot)
        b_snip = QPushButton("Snip")
        b_snip.setFixedHeight(30)
        b_snip.setCursor(Qt.CursorShape.PointingHandCursor)
        b_snip.setStyleSheet("background: rgba(255,255,255,16); border: 1px solid rgba(255,255,255,24); border-radius: 9px; font-weight: 600; font-size: 10px;")
        b_snip.clicked.connect(lambda: (win32.send_hotkey("win+shift+s"), self.show_toast("Snipping Tool")))
        b_rec = QPushButton("● Record")
        b_rec.setFixedHeight(30)
        b_rec.setCursor(Qt.CursorShape.PointingHandCursor)
        b_rec.setStyleSheet("background: rgba(255,255,255,16); border: 1px solid rgba(255,255,255,24); border-radius: 9px; font-weight: 600; font-size: 10px; color: #FB7185;")
        b_rec.clicked.connect(lambda: (win32.send_hotkey("win+alt+r"), self.show_toast("Recording toggled")))
        for b in (b_shot, b_snip, b_rec):
            btns.addWidget(b, 1)
        col.addLayout(btns)

        from PySide6.QtWidgets import QGridLayout
        grid = QGridLayout()
        grid.setSpacing(6)
        app_defs = [
            ("Explorer", "explorer.exe"),
            ("Notepad", "notepad.exe"),
            ("Calculator", "calc.exe"),
            ("Paint", "mspaint.exe"),
            ("Snipping Tool", "__snip__"),
            ("Captures Folder", "__dir__"),
        ]
        for i, (name, cmd) in enumerate(app_defs):
            b = QPushButton(name)
            b.setFixedHeight(32)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                "background: rgba(255,255,255,12); border: 1px solid rgba(255,255,255,20); "
                "border-radius: 10px; font-size: 10px; font-weight: 600;"
            )
            if cmd == "__snip__":
                b.clicked.connect(lambda: (win32.send_hotkey("win+shift+s"), self.show_toast("Snipping Tool")))
            elif cmd == "__dir__":
                b.clicked.connect(self._open_capture_dir)
            else:
                b.clicked.connect(lambda _c=False, c=cmd: win32.launch_target(c))
            grid.addWidget(b, i // 3, i % 3)
        col.addLayout(grid)

        self.cap_dir_lbl = ElidedLabel(str(self._get_capture_dir()))
        self.cap_dir_lbl.setProperty("role", "muted")
        self.cap_dir_lbl.setFont(QFont("Segoe UI Variable Text", 7))
        col.addWidget(self.cap_dir_lbl)
        return w

    def _page_discord(self) -> QWidget:
        w = QWidget()
        col = QVBoxLayout(w)
        col.setContentsMargins(8, 6, 8, 4)
        col.setSpacing(10)
        top = QHBoxLayout()
        tag = QLabel("DISCORD")
        tag.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        tag.setStyleSheet("color: #818CF8; letter-spacing: 0.9px;")
        self.disc_badge = QLabel("Offline"); self.disc_badge.setProperty("role", "muted"); self.disc_badge.setFont(QFont("Segoe UI Variable Text", 8))
        top.addWidget(tag); top.addStretch(1); top.addWidget(self.disc_badge)
        col.addLayout(top)

        mid = QHBoxLayout(); mid.setSpacing(12)
        info = QVBoxLayout(); info.setSpacing(2)
        self.disc_server = ElidedLabel("Discord not running"); self.disc_server.setFont(QFont("Segoe UI Variable Text", 12, QFont.Weight.Bold))
        self.disc_channel = ElidedLabel("Launch Discord to monitor voice & server"); self.disc_channel.setProperty("role", "muted"); self.disc_channel.setFont(QFont("Segoe UI Variable Text", 9))
        info.addWidget(self.disc_server); info.addWidget(self.disc_channel)
        mid.addLayout(info, 1)

        self.b_disc_mic = VectorIconButton("mic", size=40, icon_size=18, color="#0B0D12", fill_bg="#F2F4F8", hover_bg="#FFFFFF", radius=20)
        self.b_disc_mic.clicked.connect(lambda: self.discord and self.discord.toggle_mute())
        mid.addWidget(self.b_disc_mic)
        self.b_disc_deaf = VectorIconButton("headset", size=40, icon_size=18, color="#FFFFFF", fill_bg="rgba(255,255,255,16)", radius=20)
        self.b_disc_deaf.clicked.connect(lambda: self.discord and self.discord.toggle_deafen())
        mid.addWidget(self.b_disc_deaf)
        col.addLayout(mid)

        bot = QHBoxLayout()
        b_focus = QPushButton("Open Discord")
        b_focus.setStyleSheet("padding: 6px 12px; font-size: 10.5px; border-radius: 10px;")
        b_focus.clicked.connect(lambda: self.discord and self.discord.focus_discord())
        bot.addWidget(b_focus)
        hk = ElidedLabel(f"Hotkeys: {self._settings.discord_mute_hotkey} · {self._settings.discord_deafen_hotkey}")
        hk.setProperty("role", "muted"); hk.setFont(QFont("Segoe UI Variable Text", 8))
        bot.addWidget(hk, 1)
        col.addLayout(bot); col.addStretch(1)
        return w

    def _page_fps(self) -> QWidget:
        w = QWidget()
        r = QHBoxLayout(w)
        r.setContentsMargins(8, 6, 8, 4); r.setSpacing(14)
        left = QVBoxLayout(); left.setSpacing(3)
        tag = QLabel("FPS MONITOR"); tag.setProperty("role", "accent"); tag.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        self.fps_big = QLabel("— FPS"); self.fps_big.setFont(QFont("Segoe UI Variable Display", 20, QFont.Weight.Bold))
        self.fps_meta = QLabel("0.0 ms · DWM Live"); self.fps_meta.setProperty("role", "muted"); self.fps_meta.setFont(QFont("Segoe UI Variable Text", 8))
        sw_row = QHBoxLayout()
        self.sw_fps_notch = ToggleSwitch(self._settings.island_show_fps_pill); self.sw_fps_notch.setFixedSize(36, 20)
        self.sw_fps_notch.toggled.connect(self._on_fps_pill_toggled)
        sw_lbl = QLabel("Show in notch"); sw_lbl.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.DemiBold)); sw_lbl.setProperty("role", "muted")
        sw_row.addWidget(self.sw_fps_notch); sw_row.addWidget(sw_lbl); sw_row.addSpacing(8)
        self.b_pm_toggle = QPushButton("Accurate FPS")
        self.b_pm_toggle.setToolTip("Launch bundled Intel PresentMon (1 UAC prompt, no RTSS/Afterburner needed)")
        self.b_pm_toggle.setStyleSheet("padding: 2px 8px; font-size: 9px; border-radius: 7px;")
        self.b_pm_toggle.clicked.connect(self._on_toggle_presentmon)
        sw_row.addWidget(self.b_pm_toggle); sw_row.addStretch(1)
        left.addWidget(tag); left.addWidget(self.fps_big); left.addWidget(self.fps_meta); left.addSpacing(4); left.addLayout(sw_row)
        r.addLayout(left)
        right = QVBoxLayout()
        self.fps_spark = FpsSparkline("#F472B6")
        right.addWidget(self.fps_spark)
        stats = QHBoxLayout()
        self.g_cpu = QLabel("CPU 0%"); self.g_gpu = QLabel("GPU 0%"); self.g_ram = QLabel("RAM 0%")
        for l in (self.g_cpu, self.g_gpu, self.g_ram):
            l.setProperty("role", "muted"); l.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.DemiBold))
            stats.addWidget(l)
        right.addLayout(stats); r.addLayout(right, 1)
        return w

    def _page_focus(self) -> QWidget:
        w = QWidget()
        r = QHBoxLayout(w); r.setContentsMargins(8, 4, 8, 4); r.setSpacing(14)
        col = QVBoxLayout()
        tag = QLabel("FOCUS TIMER"); tag.setProperty("role", "accent"); tag.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
        self.f_time = QLabel("25:00"); self.f_time.setFont(QFont("Segoe UI Variable Display", 24, QFont.Weight.DemiBold))
        self.f_sub = QLabel("Stay in flow"); self.f_sub.setProperty("role", "muted"); self.f_sub.setFont(QFont("Segoe UI Variable Text", 8))
        col.addStretch(1); col.addWidget(tag); col.addWidget(self.f_time); col.addWidget(self.f_sub); col.addStretch(1)
        r.addLayout(col, 1)
        self.f_play = VectorIconButton("play", size=38, icon_size=15, color="#0B0D12", fill_bg="#F2F4F8", hover_bg="#FFFFFF", radius=19)
        self.f_play.clicked.connect(self._toggle_focus); r.addWidget(self.f_play)
        bm = VectorIconButton("minus", size=32, icon_size=13, color="#FFFFFF", fill_bg="rgba(255,255,255,16)", radius=16)
        bm.clicked.connect(lambda: self._adjust_focus(-300)); r.addWidget(bm)
        bp = VectorIconButton("plus", size=32, icon_size=13, color="#FFFFFF", fill_bg="rgba(255,255,255,16)", radius=16)
        bp.clicked.connect(lambda: self._adjust_focus(300)); r.addWidget(bp)
        return w

    def _page_shelf(self) -> QWidget:
        w = QWidget()
        col = QVBoxLayout(w); col.setContentsMargins(4, 2, 4, 2); col.setSpacing(6)
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setFixedHeight(74)
        inner = QWidget(); inner.setStyleSheet("background: transparent;")
        self.shelf_row = QHBoxLayout(inner); self.shelf_row.setContentsMargins(2, 2, 2, 2); self.shelf_row.setSpacing(6)
        sc.viewport().setStyleSheet("background: transparent;"); sc.setWidget(inner)
        col.addWidget(sc)
        bot = QHBoxLayout()
        h = QLabel("Drop files onto the notch to stash"); h.setProperty("role", "muted"); h.setFont(QFont("Segoe UI Variable Text", 8))
        btn = QPushButton("Clear"); btn.setStyleSheet("padding: 3px 10px; font-size: 10px;"); btn.clicked.connect(self._clear_shelf)
        bot.addWidget(h, 1); bot.addWidget(btn); col.addLayout(bot)
        self.refresh_shelf()
        return w

    def _page_system(self) -> QWidget:
        w = QWidget()
        r = QHBoxLayout(w); r.setContentsMargins(6, 4, 6, 4); r.setSpacing(10)
        def cell(title: str, col_hex: str):
            f = QFrame(); f.setObjectName(f"SysCell{title}")
            f.setStyleSheet(f"QFrame#SysCell{title} {{ background: rgba(255,255,255,10); border-radius: 12px; border: 1px solid rgba(255,255,255,16); }}")
            c = QVBoxLayout(f); c.setContentsMargins(12, 8, 12, 8); c.setSpacing(2)
            t = QLabel(title); t.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold)); t.setStyleSheet(f"color: {col_hex}; border: none; background: transparent;")
            v = QLabel("0%"); v.setFont(QFont("Segoe UI Variable Display", 16, QFont.Weight.DemiBold)); v.setStyleSheet("border: none; background: transparent;")
            c.addWidget(t); c.addWidget(v); r.addWidget(f, 1)
            return v
        self.s_cpu = cell("CPU", "#F472B6")
        self.s_ram = cell("RAM", "#FBBF24")
        self.s_bat = cell("POWER", "#34D399")
        btns = QVBoxLayout(); btns.setSpacing(6)
        bd = VectorIconButton("desktop", size=30, icon_size=15, color="#E5E7EB", fill_bg="rgba(255,255,255,14)", radius=9)
        bd.clicked.connect(lambda: win32.tap_key_combo(win32.VK_LWIN, win32.VK_D))
        bs = VectorIconButton("search", size=30, icon_size=15, color="#E5E7EB", fill_bg="rgba(255,255,255,14)", radius=9)
        bs.clicked.connect(lambda: win32.tap_key_combo(win32.VK_LWIN, win32.VK_S))
        btns.addWidget(bd); btns.addWidget(bs); r.addLayout(btns)
        return w

    # ── Capture helpers ───────────────────────────────────────────
    def _get_capture_dir(self) -> Path:
        raw = (self._settings.capture_directory or "").strip()
        p = Path(raw) if raw else default_capture_dir()
        return p

    def _take_screenshot(self) -> None:
        try:
            screen = QGuiApplication.primaryScreen()
            if not screen:
                return
            out_dir = self._get_capture_dir()
            out_dir.mkdir(parents=True, exist_ok=True)
            fname = out_dir / f"nimodot_{time.strftime('%Y%m%d_%H%M%S')}.png"
            pm = screen.grabWindow(0)
            pm.save(str(fname), "PNG")
            QGuiApplication.clipboard().setPixmap(pm)
            self.show_toast(f"Saved {fname.name}")
        except Exception as exc:
            self.show_toast(f"Capture error: {exc}")

    def _open_capture_dir(self) -> None:
        d = self._get_capture_dir()
        d.mkdir(parents=True, exist_ok=True)
        win32.launch_target(str(d))

    def _pick_capture_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Capture Folder", str(self._get_capture_dir()))
        if folder:
            self._settings.capture_directory = folder
            self.cap_dir_lbl.setText(folder)
            self.db.save_settings(self._settings)
            self.settings_changed.emit(self._settings)

    def _cycle_viz_theme(self) -> None:
        cur = self._settings.visualizer_theme
        idx = VIZ_THEMES.index(cur) if cur in VIZ_THEMES else 0
        nxt = VIZ_THEMES[(idx + 1) % len(VIZ_THEMES)]
        self._settings.visualizer_theme = nxt  # type: ignore[assignment]
        self.b_viz_cycle.setText(VIZ_LABELS[nxt])
        self.db.save_settings(self._settings)
        self.update_media(self._last_media)
        self.settings_changed.emit(self._settings)

    def update_discord(self, st: DiscordState) -> None:
        self._discord_state = st
        self.disc_badge.setText("Running" if st.running else "Offline")
        self.disc_badge.setStyleSheet("color: #34D399;" if st.running else "color: #858D9E;")
        self.disc_server.setText(st.server_or_view)
        self.disc_channel.setText(st.channel or ("Click below to open Discord" if not st.running else "Voice ready"))
        self.b_disc_mic.set_icon("mic_off" if st.mic_muted else "mic", "#FB7185" if st.mic_muted else "#0B0D12")
        self.b_disc_deaf.set_icon("headset_off" if st.deafened else "headset", "#FB7185" if st.deafened else "#FFFFFF")

    def _on_fps_pill_toggled(self, checked: bool) -> None:
        self._settings.island_show_fps_pill = checked
        self.fps_chip.setVisible(checked)
        self.db.save_settings(self._settings)
        self.settings_changed.emit(self._settings)

    def _on_toggle_presentmon(self) -> None:
        if not hasattr(self.monitor, "toggle_presentmon"):
            return
        ok, msg = self.monitor.toggle_presentmon()
        active = bool(getattr(getattr(self.monitor, "presentmon", None), "is_running", False))
        self.b_pm_toggle.setText("Stop FPS" if active else "Accurate FPS")
        self.show_toast(msg if ok else msg[:26])

    def _select_tab(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        for i, btn in enumerate(self.tab_buttons):
            btn.set_active(i == idx)
        if hasattr(self, "page_dots"):
            self.page_dots.set_active(idx)

    def _is_flush_top(self) -> bool:
        return self._settings.island_style in ("edge_notch", "glass_dock", "compact_bar")

    def set_expanded_ui(self, expanded: bool) -> None:
        self._expanded = expanded
        self.compact_view.setVisible(not expanded)
        self.expanded_view.setVisible(expanded)
        flush = self._is_flush_top()
        pad_x = 22 if self._settings.island_style == "edge_notch" else 14
        self._lay.setContentsMargins(pad_x, 8 if (expanded and self._settings.island_style == "glass_dock") else (4 if expanded else 3), pad_x, 8 if expanded else 4)
        self.glass.apply_style(
            radius=20.0 if expanded else 18.0,
            notch_top=(self._settings.island_style == "edge_notch"),
            glass_dock_bar=(self._settings.island_style == "glass_dock"),
        )
        if not flush:
            self.glass.apply_style(notch_top=False)

    def apply_settings(self, s: AppSettings) -> None:
        self._settings = s
        self.setStyleSheet(build_pill_stylesheet(s.theme))
        th = get_theme(s.theme)
        icon_fg = th.text_primary
        sub_fg = th.text_secondary
        chip_bg = "rgba(0,0,0,18)" if th.is_light else "rgba(255,255,255,14)"
        for btn in self.tab_buttons:
            btn.set_colors(icon_fg)
        for btn in (self.b_prev, self.b_next):
            btn.set_colors(icon_fg)
        for btn in (self.b_mute, self.b_vd, self.b_vu):
            btn.set_colors(sub_fg)
        self.btn_cfg.set_colors(icon_fg, fill_bg=chip_bg)
        if self.btn_up is not None:
            self.btn_up.set_colors(icon_fg)
        self.seek_bar.set_light_mode(th.is_light)
        if hasattr(self, "page_dots"):
            self.page_dots.set_light_mode(th.is_light)
        for btn in self.findChildren(ToggleSwitch):
            btn.set_light_mode(th.is_light)
        self.glass.apply_style(
            theme_id=s.theme,
            opacity=s.glass_opacity,
            enable_sheen=s.enable_cursor_sheen,
            enable_specular=s.enable_specular_border,
            notch_top=(s.island_style == "edge_notch"),
            glass_dock_bar=(s.island_style == "glass_dock"),
        )
        pad_x = 22 if s.island_style == "edge_notch" else 14
        self._lay.setContentsMargins(pad_x, 8 if (self._expanded and s.island_style == "glass_dock") else (4 if self._expanded else 3), pad_x, 8 if self._expanded else 4)
        self.nimo_compact.setVisible(s.companion_enabled)
        self.nimo_exp.setVisible(s.companion_enabled)
        for bot in (self.nimo_compact, self.nimo_exp):
            bot.apply_settings(s.theme, s.companion_mood, s.companion_sleeping, s.companion_follow_cursor, s.companion_react_music)
        self.compact_clock.setVisible(s.island_show_clock)
        self.fps_chip.setVisible(s.island_show_fps_pill)
        self.sw_fps_notch.setChecked(s.island_show_fps_pill, animate=False)
        if hasattr(self, "shortcut_hint"):
            self.shortcut_hint.setVisible(s.island_show_shortcuts_hint)
        if hasattr(self, "privacy_dots"):
            self.privacy_dots.set_status(
                bool(self._last_privacy.get("mic_active")),
                bool(self._last_privacy.get("cam_active")),
                s.island_show_privacy_dots,
            )
        self.b_viz_cycle.setText(VIZ_LABELS.get(s.visualizer_theme, "Bars"))
        self.cap_dir_lbl.setText(str(self._get_capture_dir()))
        self.update_media(self._last_media)
        self._update_compact_text()

    def update_telemetry(self, snap: SystemTelemetry) -> None:
        t = get_theme(self._settings.theme)
        fps_i = int(round(snap.fps_estimate))
        self.fps_chip.setText(f"{fps_i}")
        self.fps_big.setText(f"{fps_i} FPS")
        self.fps_meta.setText(f"{snap.frame_time_ms:.1f} ms · {snap.fps_source}")
        self.fps_spark.push(snap.fps_estimate, t.accent_hex if t.category == "Gaming" else "#F472B6")
        if hasattr(self, "b_pm_toggle"):
            pm_on = bool(getattr(getattr(self.monitor, "presentmon", None), "is_running", False))
            self.b_pm_toggle.setText("Stop FPS" if pm_on else "Accurate FPS")
        self.g_cpu.setText(f"CPU {snap.cpu_percent:.0f}%")
        self.g_gpu.setText(f"GPU {snap.gpu_percent:.0f}%" if snap.gpu_percent is not None else f"{snap.refresh_hz}Hz")
        self.g_ram.setText(f"RAM {snap.ram_percent:.0f}%")
        self.s_cpu.setText(f"{snap.cpu_percent:.0f}%")
        self.s_ram.setText(f"{snap.ram_percent:.0f}%")
        self.s_bat.setText(f"{snap.battery_percent}%" if snap.has_battery else "AC")
        self.vol_lbl.setText("Muted" if snap.is_muted else f"{snap.volume_percent}%")
        if hasattr(self, "qc_vol_sl"):
            self.qc_vol_sl.blockSignals(True)
            self.qc_vol_sl.setValue(int(snap.volume_percent))
            self.qc_vol_sl.blockSignals(False)
            self.qc_vol_lbl.setText("Mute" if snap.is_muted else f"{snap.volume_percent}%")
        self.b_mute.set_icon("mute" if snap.is_muted else "volume")
        is_gaming = self._settings.gaming_mode_auto and (snap.fullscreen_app or self._settings.companion_mood == "gaming")
        for bot in (self.nimo_compact, self.nimo_exp):
            bot.update_context(self._last_media.is_playing, snap.cpu_percent, snap.is_charging and snap.has_battery, is_gaming)

    def update_media(self, m: MediaState) -> None:
        self._last_media = m
        self.m_source.setText((m.source_app or "MEDIA").upper())
        self.m_title.setText(m.title)
        self.m_artist.setText(m.artist)
        self.b_play.set_icon("pause" if m.is_playing else "play")

        glow_hex = m.cover_color if (m.has_session and m.cover_color and self._settings.media_cover_glow) else ""
        self.glass.set_dynamic_glow(glow_hex if m.is_playing else (glow_hex if m.has_session else None))
        th_m = get_theme(self._settings.theme)
        play_accent = glow_hex or th_m.accent_hex
        if m.has_session:
            self.b_play.set_colors("#090B10", fill_bg=play_accent, hover_bg="#FFFFFF")
        elif th_m.is_light:
            self.b_play.set_colors("#FFFFFF", fill_bg=th_m.text_primary, hover_bg=th_m.accent_hex)
        else:
            self.b_play.set_colors("#090B10", fill_bg="#F2F4F8", hover_bg="#FFFFFF")
        self.exp_cover.set_cover(m.thumbnail_path, glow_hex)
        self.compact_cover.set_cover(m.thumbnail_path, glow_hex)
        self.compact_cover.setVisible(bool(m.has_session and m.thumbnail_path))

        viz_color = glow_hex or get_theme(self._settings.theme).accent_hex
        show_viz = bool(m.is_playing and self._settings.island_show_visualizer)
        self.mini_viz.set_state(show_viz, viz_color, self._settings.visualizer_theme)
        self.exp_viz.set_state(show_viz, viz_color, self._settings.visualizer_theme)

        self.seek_bar.set_progress(m.position_s, m.duration_s, viz_color if m.has_session else "")
        self.t_pos.setText(_fmt_time(m.position_s))
        rem = max(0.0, m.duration_s - m.position_s) if m.duration_s > 0 else 0.0
        self.t_rem.setText(f"-{_fmt_time(rem)}")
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
        elif self._last_media.is_playing and self._last_media.has_session:
            self.compact_title.setText(self._last_media.title[:16])
        else:
            self.compact_title.setText("")

    def refresh_shelf(self) -> None:
        while self.shelf_row.count():
            it = self.shelf_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        items = self.db.get_shelf()
        if not items:
            lbl = QLabel("Empty shelf"); lbl.setProperty("role", "muted"); lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.shelf_row.addWidget(lbl, 1)
            return
        for it in items:
            b = QPushButton(it.name[:14]); b.setToolTip(it.path)
            b.clicked.connect(lambda _c=False, p=it.path: win32.launch_target(p))
            self.shelf_row.addWidget(b)
        self.shelf_row.addStretch(1)

    def _clear_shelf(self) -> None:
        self.db.clear_shelf(); self.refresh_shelf()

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
            self._focus_running = False; self._focus_timer.stop(); self.f_play.set_icon("play")
            self.show_toast("Focus done!")

    def _on_pet(self, msg: str) -> None:
        self._settings.pet_count += 1
        self.db.save_settings(self._settings)
        self.show_toast(msg)
        self.petted.emit(msg)


class IslandWindow(QWidget):
    open_settings_requested = Signal()
    settings_changed = Signal(object)
    petted = Signal(str)

    COMPACT_NOTCH = (254, 38)
    COMPACT_PILL = (242, 38)
    COMPACT_SLIM = (212, 34)
    EXPANDED_SIZE = (636, 222)

    def __init__(
        self,
        db: Database,
        monitor: SystemMonitorService,
        media: MediaService,
        discord: DiscordService | None = None,
        clipboard: ClipboardHistoryService | None = None,
    ) -> None:
        super().__init__(None)
        self.db = db
        self.monitor = monitor
        self.media = media
        self._settings = db.load_settings()
        self._expanded = False
        self._pinned = False
        self._anim_progress = 0.0
        self._anim_target = 0.0
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)  # True 60 FPS smooth downward unfurl!
        self._anim_timer.timeout.connect(self._step_anim)

        self.setWindowTitle("NIMODOT Island")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAcceptDrops(True)
        self.setMinimumSize(0, 0)

        # No outer layout manager so content animates smoothly inside fixed DWM canvas (zero flicker!)
        self.content = IslandContentWidget(db, monitor, media, discord=discord, clipboard=clipboard)
        self.content.setParent(self)
        self.content.open_settings_requested.connect(self.open_settings_requested.emit)
        self.content.collapse_requested.connect(self._force_collapse)
        self.content.settings_changed.connect(self.settings_changed.emit)
        self.content.petted.connect(self.petted.emit)

        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.setInterval(340)
        self._collapse_timer.timeout.connect(self._maybe_collapse)

        self.apply_settings(self._settings)
        r0 = self._target_rect(False)
        self.setGeometry(r0)
        self.content.setGeometry(0, 0, r0.width(), r0.height())

    def _target_rect(self, expanded: bool) -> QRect:
        sx, sy, sw, _sh = win32.get_screen_geometry()
        st = self._settings.island_style
        if expanded:
            w, h = NOTCH_EXPANDED_SIZES.get(self._settings.notch_size, self.EXPANDED_SIZE)
            w = min(w, sw - 24)
        else:
            extra = 34 if self._settings.island_show_fps_pill else 0
            if st == "compact_bar":
                bw, bh = self.COMPACT_SLIM
            elif st in ("edge_notch", "glass_dock"):
                bw, bh = self.COMPACT_NOTCH
            else:
                bw, bh = self.COMPACT_PILL
            w, h = bw + extra, bh
        x = sx + (sw - w) // 2
        y = sy if st in ("edge_notch", "glass_dock", "compact_bar") else sy + self._settings.island_top_offset
        return QRect(x, y, w, h)

    def apply_settings(self, s: AppSettings) -> None:
        self._settings = s
        self.setVisible(s.island_enabled)
        self.content.apply_settings(s)
        if not self._anim_timer.isActive():
            tr = self._target_rect(self._expanded)
            self.setGeometry(tr)
            self.content.setGeometry(0, 0, tr.width(), tr.height())

    def update_telemetry(self, snap: SystemTelemetry) -> None:
        self.content.update_telemetry(snap)

    def update_media(self, m: MediaState) -> None:
        self.content.update_media(m)

    def update_discord(self, st: DiscordState) -> None:
        self.content.update_discord(st)

    def refresh_shelf(self) -> None:
        self.content.refresh_shelf()

    def show_toast(self, msg: str) -> None:
        self.content.show_toast(msg)

    def set_expanded(self, expand: bool) -> None:
        if self._expanded == expand:
            return
        self._expanded = expand
        self._anim_target = 1.0 if expand else 0.0
        exp_rect = self._target_rect(True)

        if not self._settings.enable_animations:
            self._anim_timer.stop()
            self._anim_progress = self._anim_target
            self.content.set_expanded_ui(expand)
            tr = self._target_rect(expand)
            self.setGeometry(tr)
            self.content.setGeometry(0, 0, tr.width(), tr.height())
            return

        # Pre-allocate top-level window ONCE so DWM never reallocates backing store per frame!
        if self.geometry() != exp_rect:
            self.setGeometry(exp_rect)
        if expand:
            self.content.set_expanded_ui(True)
        self._apply_anim_frame()
        if not self._anim_timer.isActive():
            self._anim_timer.start()

    def _apply_anim_frame(self) -> None:
        cr = self._target_rect(False)
        er = self._target_rect(True)
        t = max(0.0, min(1.0, self._anim_progress))
        # Smooth OutQuart downward curtain glide
        inv = 1.0 - t
        eased_h = 1.0 - inv * inv * inv * inv
        eased_w = 1.0 - (1.0 - min(1.0, t * 1.45)) ** 3
        cw = int(round(cr.width() + (er.width() - cr.width()) * eased_w))
        ch = int(round(cr.height() + (er.height() - cr.height()) * eased_h))
        cx = (er.width() - cw) // 2
        self.content.setGeometry(cx, 0, cw, ch)

    def _step_anim(self) -> None:
        step = 0.072 if self._anim_target > self._anim_progress else 0.095
        if self._anim_target > self._anim_progress:
            self._anim_progress = min(1.0, self._anim_progress + step)
        else:
            self._anim_progress = max(0.0, self._anim_progress - step)
        self._apply_anim_frame()
        if self._anim_progress == self._anim_target:
            self._anim_timer.stop()
            if not self._expanded:
                self.content.set_expanded_ui(False)
                cr = self._target_rect(False)
                self.setGeometry(cr)
                self.content.setGeometry(0, 0, cr.width(), cr.height())

    def wheelEvent(self, e) -> None:
        if self._expanded:
            delta = e.angleDelta().y()
            if delta != 0:
                cur = self.content.stack.currentIndex()
                cnt = self.content.stack.count()
                nxt = (cur - 1) % cnt if delta > 0 else (cur + 1) % cnt
                self.content._select_tab(nxt)
                e.accept()
                return
        super().wheelEvent(e)

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape and self._expanded:
            self._force_collapse()
            e.accept()
            return
        super().keyPressEvent(e)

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
            self.content._select_tab(7)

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
        tr = self._target_rect(self._expanded)
        self.setGeometry(tr)
        self.content.setGeometry(0, 0, tr.width(), tr.height())
