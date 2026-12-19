"""OpenPixel-inspired OLED Liquid Glass desktop widgets: Clock, 3-Line System Graph, Focus Ring, Week Calendar, Media, FPS & Note."""
from __future__ import annotations

import calendar
import datetime
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..core.database import Database
from ..core.models import AppSettings, MediaState, SystemTelemetry, WidgetConfig
from ..services import win32
from ..services.media import MediaService
from .controls import VectorIconButton
from .glass import LiquidGlassPanel, build_pill_stylesheet
from .island import FpsSparkline


class MultiMetricGraphWidget(QWidget):
    """Crisp 3-curve live sparkline graph (CPU pink, GPU purple, RAM amber)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(78)
        self.cpu_vals: list[float] = [8.0] * 24
        self.gpu_vals: list[float] = [5.0] * 24
        self.ram_vals: list[float] = [55.0] * 24
        self.cpu_now = 0.0
        self.gpu_now: float | None = None
        self.ram_now = 0.0
        self.net_down = 0.0
        self.net_up = 0.0

    def push(self, snap: SystemTelemetry) -> None:
        self.cpu_now = snap.cpu_percent
        self.gpu_now = snap.gpu_percent
        self.ram_now = snap.ram_percent
        self.net_down = snap.net_down_mbps
        self.net_up = snap.net_up_mbps
        self.cpu_vals = (self.cpu_vals + [snap.cpu_percent])[-28:]
        self.gpu_vals = (self.gpu_vals + [snap.gpu_percent or 0.0])[-28:]
        self.ram_vals = (self.ram_vals + [snap.ram_percent])[-28:]
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        rows = [
            ("CPU", self.cpu_vals, f"{self.cpu_now:.0f}%", "#F472B6"),
            ("GPU", self.gpu_vals, f"{self.gpu_now:.0f}%" if self.gpu_now is not None else "—", "#A855F7"),
            ("RAM", self.ram_vals, f"{self.ram_now:.0f}%", "#F59E0B"),
        ]
        for idx, (label, vals, val_txt, col_hex) in enumerate(rows):
            y0 = idx * 24.0 + 4.0
            p.setPen(QColor("#9CA3AF"))
            p.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.DemiBold))
            p.drawText(QRectF(0, y0, 34, 18), Qt.AlignmentFlag.AlignVCenter, label)

            gx0, gx1 = 38.0, w - 40.0
            path = QPainterPath()
            for i, v in enumerate(vals):
                x = gx0 + (i / max(1, len(vals) - 1)) * (gx1 - gx0)
                y = y0 + 15.0 - max(0.0, min(100.0, v)) / 100.0 * 12.0
                path.moveTo(x, y) if i == 0 else path.lineTo(x, y)
            p.setPen(QPen(QColor(col_hex), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)

            p.setPen(QColor("#F3F4F6"))
            p.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
            p.drawText(QRectF(w - 36, y0, 36, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, val_txt)


class CircularRingWidget(QWidget):
    """Minimal circular progress ring for Focus Timer."""

    def __init__(self, size: int = 68, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.progress = 1.0
        self.label = "25:00"

    def set_state(self, progress: float, label: str) -> None:
        self.progress = max(0.0, min(1.0, progress))
        self.label = label
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        p.setPen(QPen(QColor(255, 255, 255, 28), 3.2))
        p.drawEllipse(r)
        p.setPen(QPen(QColor("#F2F4F8"), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(r, 90 * 16, int(-self.progress * 360 * 16))
        p.setPen(QColor("#FFFFFF"))
        p.setFont(QFont("Segoe UI Variable Display", 10, QFont.Weight.Bold))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.label)


class DesktopWidgetWindow(QWidget):
    open_settings_requested = Signal()

    def __init__(self, config: WidgetConfig, db: Database, media: MediaService) -> None:
        super().__init__(None)
        self.config = config
        self.db = db
        self.media = media
        self._settings = db.load_settings()
        self._drag_offset: QPoint | None = None
        self._focus_total = 25 * 60
        self._focus_left = 25 * 60
        self._focus_running = False

        self.setWindowTitle(f"NIMODOT Widget - {config.type}")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnBottomHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        sizes = {
            "clock": (256, 118),
            "focus_ring": (256, 108),
            "system_pulse": (256, 134),
            "week_calendar": (278, 122),
            "media_deck": (256, 116),
            "gaming_fps": (256, 134),
            "quick_note": (256, 168),
        }
        w, h = sizes.get(config.type, (256, 128))
        self.setFixedSize(w, h)
        self.move(config.left, config.top)

        outer = QVBoxLayout(self)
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

        self._body = QVBoxLayout(self.glass)
        self._body.setContentsMargins(16, 14, 16, 12)
        self._body.setSpacing(6)
        self._build_content()

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._on_tick)
        if config.type in ("clock", "focus_ring"):
            self._timer.start()
            if config.type == "clock":
                self._update_clock()

        self.apply_settings(self._settings)

    def _build_content(self) -> None:
        t = self.config.type

        if t == "clock":
            top = QHBoxLayout()
            self.lbl_time = QLabel("4:30")
            self.lbl_time.setFont(QFont("Segoe UI Variable Display", 24, QFont.Weight.Bold))
            self.lbl_ampm = QLabel("PM")
            self.lbl_ampm.setProperty("role", "muted")
            self.lbl_ampm.setFont(QFont("Segoe UI Variable Text", 10, QFont.Weight.DemiBold))
            self.lbl_day = QLabel("SAT")
            self.lbl_day.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.Bold))
            self.lbl_day.setStyleSheet("color: #F472B6;")
            top.addWidget(self.lbl_time)
            top.addWidget(self.lbl_ampm, 0, Qt.AlignmentFlag.AlignBottom)
            top.addStretch(1)
            top.addWidget(self.lbl_day, 0, Qt.AlignmentFlag.AlignTop)
            self._body.addLayout(top)
            self.lbl_date = QLabel("December 19, 2026")
            self.lbl_date.setProperty("role", "muted")
            self.lbl_date.setFont(QFont("Segoe UI Variable Text", 9))
            self._body.addWidget(self.lbl_date)

        elif t == "focus_ring":
            row = QHBoxLayout()
            row.setSpacing(14)
            self.ring = CircularRingWidget(68)
            row.addWidget(self.ring)
            right = QVBoxLayout()
            right.setSpacing(4)
            title = QLabel("Focus timer")
            title.setFont(QFont("Segoe UI Variable Text", 11, QFont.Weight.Bold))
            sub = QLabel("25 + 5 min")
            sub.setProperty("role", "muted")
            sub.setFont(QFont("Segoe UI Variable Text", 8))
            btns = QHBoxLayout()
            btns.setSpacing(6)
            self.fr_play = VectorIconButton("play", size=28, icon_size=12, color="#0B0D12", fill_bg="#F2F4F8", hover_bg="#FFFFFF", radius=14)
            self.fr_play.clicked.connect(self._toggle_focus)
            bm = VectorIconButton("minus", size=26, icon_size=11, color="#D5DAE3", fill_bg="rgba(255,255,255,18)", radius=8)
            bm.clicked.connect(lambda: self._adjust_focus(-300))
            bp = VectorIconButton("plus", size=26, icon_size=11, color="#D5DAE3", fill_bg="rgba(255,255,255,18)", radius=8)
            bp.clicked.connect(lambda: self._adjust_focus(300))
            btns.addWidget(self.fr_play)
            btns.addWidget(bm)
            btns.addWidget(bp)
            btns.addStretch(1)
            right.addWidget(title)
            right.addWidget(sub)
            right.addLayout(btns)
            row.addLayout(right, 1)
            self._body.addLayout(row)

        elif t == "system_pulse":
            self.graph = MultiMetricGraphWidget()
            self._body.addWidget(self.graph)
            self.lbl_net = QLabel("↓ 0.0 Mbps   ↑ 0.0 Mbps")
            self.lbl_net.setProperty("role", "muted")
            self.lbl_net.setFont(QFont("Segoe UI Variable Text", 8))
            self._body.addWidget(self.lbl_net)

        elif t == "week_calendar":
            now = datetime.date.today()
            hdr = QHBoxLayout()
            big_d = QLabel(f"{now.day}")
            big_d.setFont(QFont("Segoe UI Variable Display", 20, QFont.Weight.Bold))
            hdr.addWidget(big_d)
            meta = QVBoxLayout()
            meta.setSpacing(0)
            wd = QLabel(now.strftime("%a").upper())
            wd.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
            wd.setStyleSheet("color: #F472B6;")
            mo = QLabel(now.strftime("%b").upper())
            mo.setProperty("role", "muted")
            mo.setFont(QFont("Segoe UI Variable Text", 8))
            meta.addWidget(wd)
            meta.addWidget(mo)
            hdr.addLayout(meta)
            hdr.addStretch(1)
            wk = QLabel(f"Week {now.isocalendar()[1]}")
            wk.setProperty("role", "muted")
            wk.setFont(QFont("Segoe UI Variable Text", 8))
            hdr.addWidget(wk)
            self._body.addLayout(hdr)

            # 7-day strip starting Sunday
            sun = now - datetime.timedelta(days=(now.weekday() + 1) % 7)
            strip = QHBoxLayout()
            strip.setSpacing(4)
            for i in range(7):
                d = sun + datetime.timedelta(days=i)
                is_today = (d == now)
                cell = QVBoxLayout()
                cell.setSpacing(2)
                c_lbl = QLabel(d.strftime("%a")[0])
                c_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                c_lbl.setFont(QFont("Segoe UI Variable Text", 7, QFont.Weight.Bold))
                c_lbl.setStyleSheet(f"color: {'#F472B6' if is_today else '#7A8294'};")
                n_lbl = QLabel(str(d.day))
                n_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                n_lbl.setFixedSize(28, 24)
                n_lbl.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.Bold))
                if is_today:
                    n_lbl.setStyleSheet("background: #BE5677; color: #FFFFFF; border-radius: 10px;")
                else:
                    n_lbl.setStyleSheet("color: #E5E7EB;")
                cell.addWidget(c_lbl)
                cell.addWidget(n_lbl, 0, Qt.AlignmentFlag.AlignCenter)
                strip.addLayout(cell)
            self._body.addLayout(strip)

        elif t == "media_deck":
            self.med_title = QLabel("Nothing playing")
            self.med_title.setFont(QFont("Segoe UI Variable Text", 11, QFont.Weight.Bold))
            self.med_artist = QLabel("Play music or video")
            self.med_artist.setProperty("role", "muted")
            self.med_artist.setFont(QFont("Segoe UI Variable Text", 8))
            self._body.addWidget(self.med_title)
            self._body.addWidget(self.med_artist)
            self._body.addStretch(1)
            row = QHBoxLayout()
            row.addStretch(1)
            bp = VectorIconButton("prev", size=28, icon_size=13, color="#FFFFFF")
            bp.clicked.connect(self.media.prev_track)
            self.med_play = VectorIconButton("play", size=34, icon_size=14, color="#0B0D12", fill_bg="#F2F4F8", hover_bg="#FFFFFF", radius=17)
            self.med_play.clicked.connect(self.media.toggle_play_pause)
            bn = VectorIconButton("next", size=28, icon_size=13, color="#FFFFFF")
            bn.clicked.connect(self.media.next_track)
            for b in (bp, self.med_play, bn):
                row.addWidget(b)
            row.addStretch(1)
            self._body.addLayout(row)

        elif t == "gaming_fps":
            top = QHBoxLayout()
            tag = QLabel("GAMING FPS")
            tag.setProperty("role", "accent")
            tag.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
            self.fps_src = QLabel("DWM Hz")
            self.fps_src.setProperty("role", "muted")
            self.fps_src.setFont(QFont("Segoe UI Variable Text", 8))
            top.addWidget(tag)
            top.addStretch(1)
            top.addWidget(self.fps_src)
            self._body.addLayout(top)
            self.fps_big = QLabel("144 FPS")
            self.fps_big.setFont(QFont("Segoe UI Variable Display", 20, QFont.Weight.Bold))
            self._body.addWidget(self.fps_big)
            self.fps_spark = FpsSparkline("#F472B6")
            self._body.addWidget(self.fps_spark)
            self.fps_sub = QLabel("6.9 ms · CPU 0%")
            self.fps_sub.setProperty("role", "muted")
            self.fps_sub.setFont(QFont("Segoe UI Variable Text", 8))
            self._body.addWidget(self.fps_sub)

        elif t == "quick_note":
            tag = QLabel("QUICK NOTE")
            tag.setProperty("role", "accent")
            tag.setFont(QFont("Segoe UI Variable Text", 8, QFont.Weight.Bold))
            self._body.addWidget(tag)
            self.note_edit = QTextEdit()
            self.note_edit.setPlainText(self.config.note_text)
            self.note_edit.setStyleSheet("background: transparent; border: none; padding: 0; font-size: 11px;")
            self.note_edit.textChanged.connect(self._on_note_changed)
            self._body.addWidget(self.note_edit, 1)

    def apply_settings(self, s: AppSettings) -> None:
        self._settings = s
        self.setStyleSheet(build_pill_stylesheet(s.theme))
        self.glass.apply_style(
            theme_id=s.theme,
            opacity=s.glass_opacity,
            enable_sheen=s.enable_cursor_sheen,
            enable_specular=s.enable_specular_border,
        )
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.config.type == "gaming_fps" and s.gaming_fps_overlay:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags |= Qt.WindowType.WindowStaysOnBottomHint
        if self.windowFlags() != flags:
            self.setWindowFlags(flags)
        show = (s.widgets_enabled and self.config.enabled) or (self.config.type == "gaming_fps" and s.gaming_fps_overlay)
        self.setVisible(show)

    def _on_tick(self) -> None:
        if self.config.type == "clock":
            self._update_clock()
        elif self.config.type == "focus_ring" and self._focus_running:
            if self._focus_left > 0:
                self._focus_left -= 1
            else:
                self._focus_running = False
                self.fr_play.set_icon("play")
            m, s = divmod(self._focus_left, 60)
            self.ring.set_state(self._focus_left / max(1, self._focus_total), f"{m:02d}:{s:02d}")

    def _update_clock(self) -> None:
        now = time.localtime()
        self.lbl_time.setText(time.strftime("%I:%M", now).lstrip("0") or "12:00")
        self.lbl_ampm.setText(time.strftime("%p", now))
        self.lbl_day.setText(time.strftime("%a", now).upper())
        self.lbl_date.setText(time.strftime("%B %d, %Y", now))

    def _toggle_focus(self) -> None:
        self._focus_running = not self._focus_running
        self.fr_play.set_icon("pause" if self._focus_running else "play")

    def _adjust_focus(self, delta: int) -> None:
        self._focus_total = max(60, min(7200, self._focus_total + delta))
        self._focus_left = self._focus_total
        m, s = divmod(self._focus_left, 60)
        self.ring.set_state(1.0, f"{m:02d}:{s:02d}")

    def update_telemetry(self, snap: SystemTelemetry) -> None:
        if self.config.type == "system_pulse":
            self.graph.push(snap)
            self.lbl_net.setText(f"↓ {snap.net_down_mbps:.1f} Mbps    ↑ {snap.net_up_mbps:.1f} Mbps")
        elif self.config.type == "gaming_fps":
            self.fps_src.setText(snap.fps_source)
            self.fps_big.setText(f"{int(round(snap.fps_estimate))} FPS")
            self.fps_spark.push(snap.fps_estimate)
            gpu = f"GPU {snap.gpu_percent:.0f}%" if snap.gpu_percent is not None else f"{snap.refresh_hz}Hz"
            self.fps_sub.setText(f"{snap.frame_time_ms:.1f} ms · CPU {snap.cpu_percent:.0f}% · {gpu}")

    def update_media(self, m: MediaState) -> None:
        if self.config.type == "media_deck":
            self.med_title.setText(m.title[:24])
            self.med_artist.setText(m.artist[:30])
            self.med_play.set_icon("pause" if m.is_playing else "play")

    def _on_note_changed(self) -> None:
        self.config.note_text = self.note_edit.toPlainText()
        self.db.upsert_widget(self.config)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and not self.config.locked:
            self._drag_offset = e.globalPosition().toPoint() - self.pos()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if self._drag_offset is not None and not self.config.locked:
            self.move(e.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:
        if self._drag_offset is not None:
            self._drag_offset = None
            self.config.left = self.x()
            self.config.top = self.y()
            self.db.upsert_widget(self.config)
        super().mouseReleaseEvent(e)

    def contextMenuEvent(self, e) -> None:
        menu = QMenu(self)
        a_lock = QAction("Unlock Position" if self.config.locked else "Lock Position", self)
        a_lock.triggered.connect(lambda: self._flip_lock())
        a_hide = QAction("Hide Widget", self)
        a_hide.triggered.connect(lambda: self._hide_self())
        a_set = QAction("Open Settings", self)
        a_set.triggered.connect(self.open_settings_requested.emit)
        menu.addAction(a_lock)
        menu.addAction(a_hide)
        menu.addSeparator()
        menu.addAction(a_set)
        menu.exec(e.globalPos())

    def _flip_lock(self) -> None:
        self.config.locked = not self.config.locked
        self.db.upsert_widget(self.config)

    def _hide_self(self) -> None:
        self.config.enabled = False
        self.db.upsert_widget(self.config)
        self.hide()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        win32.set_tool_window(int(self.winId()), no_activate=(self.config.type != "quick_note"))
