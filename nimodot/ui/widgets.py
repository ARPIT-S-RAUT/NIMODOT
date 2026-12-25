"""OpenPixel-inspired OLED Liquid Glass desktop widgets: Clock, 3-Line System Graph, Focus Ring, Week Calendar, Media, FPS & Note."""
from __future__ import annotations

import calendar
import datetime
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QPainter, QPainterPath, QPainterPathStroker, QPen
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


class MondClockWidget(QWidget):
    """Exact Mond / Anurati-style transparent desktop clock drawn with crisp pure-vector stencil glyphs.

    Zero external font files required — every uppercase weekday letter (MONDAY..SUNDAY) is rendered
    as unified continuous QPainterPath geometry matching the Anurati reference (chunky beveled cuts,
    seamless curves, open stencil gaps, and exact visual centering).
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._weekday = "FRIDAY"
        self._date_str = "25 DECEMBER, 2026."
        self._time_str = "- 23:37 -"
        self.refresh()

    def refresh(self, now: time.struct_time | None = None) -> None:
        t = now or time.localtime()
        self._weekday = time.strftime("%A", t).upper()
        day_num = int(time.strftime("%d", t))
        month_name = time.strftime("%B", t).upper()
        year = time.strftime("%Y", t)
        self._date_str = f"{day_num} {month_name}, {year}."
        self._time_str = f"- {time.strftime('%H:%M', t)} -"
        self.update()

    @staticmethod
    def _build_glyph_path(ch: str, x: float, y: float, w: float, h: float, sw: float) -> QPainterPath:
        """Builds a single unified Anurati-style stencil glyph path inside (x, y, w, h)."""
        out = QPainterPath()
        out.setFillRule(Qt.FillRule.WindingFill)

        def add_poly(pts: list[tuple[float, float]]) -> None:
            sub = QPainterPath()
            sub.moveTo(x + pts[0][0] * w, y + pts[0][1] * h)
            for px, py in pts[1:]:
                sub.lineTo(x + px * w, y + py * h)
            sub.closeSubpath()
            out.addPath(sub)

        t = sw / max(1.0, h)   # stroke thickness ratio vs height
        v = sw / max(1.0, w)   # stroke thickness ratio vs width
        pad = sw * 0.5

        if ch == "F":
            # Compact Anurati F: beveled top bar + crisp mid bar connected to vertical left stem
            add_poly([(0.0, 0.0), (0.98, 0.0), (0.98, t), (0.20, t)])
            add_poly([(0.0, 0.38), (1.0, 0.38), (1.0, 0.38 + t), (v, 0.38 + t), (v, 1.0), (0.0, 1.0)])
        elif ch == "R":
            # Exact Anurati R: continuous beveled top bar -> right semicircular bowl -> diagonal leg (no left crossbar!)
            # Compute bowl geometry so outer arc spans y=[0, 0.58*h] cleanly
            bh = h * 0.58
            r_out = bh * 0.5
            r_in = max(1.0, r_out - sw)
            cx = x + w - r_out
            cy = y + r_out
            # Top bar + outer semicircle + inner return as one seamless closed contour
            bowl = QPainterPath()
            bowl.moveTo(x, y)
            bowl.lineTo(cx, y)
            bowl.arcTo(QRectF(cx - r_out, y, r_out * 2, bh), 90, -180)
            # Bottom of bowl extends slightly left to feed the diagonal leg smoothly
            leg_join_x = x + w * 0.34
            bowl.lineTo(leg_join_x, y + bh)
            bowl.lineTo(leg_join_x, y + bh - sw)
            bowl.lineTo(cx, y + bh - sw)
            bowl.arcTo(QRectF(cx - r_in, y + sw, r_in * 2, bh - 2 * sw), -90, 180)
            bowl.lineTo(x + w * 0.19, y + sw)
            bowl.closeSubpath()
            out.addPath(bowl)
            # Crisp diagonal leg dropping from bottom-left of bowl to bottom-right with flat horizontal cut
            add_poly([
                (0.34, 0.58 - t),
                (0.34 + v * 1.18, 0.58 - t),
                (0.95, 1.0),
                (0.95 - v * 1.18, 1.0),
            ])
        elif ch == "I":
            # Chunky vertical bar with top-right (\) and bottom-right (/) beveled corners
            add_poly([(0.0, 0.0), (1.0, 0.16), (1.0, 0.84), (0.0, 1.0)])
        elif ch == "D":
            # Seamless Anurati D: beveled top & bottom left ends flowing into a single semicircular right arc
            r_out = h * 0.5
            r_in = max(1.0, r_out - sw)
            cx = x + w - r_out
            dp = QPainterPath()
            dp.moveTo(x, y)
            dp.lineTo(cx, y)
            dp.arcTo(QRectF(cx - r_out, y, r_out * 2, h), 90, -180)
            dp.lineTo(x, y + h)
            dp.lineTo(x + w * 0.19, y + h - sw)
            dp.lineTo(cx, y + h - sw)
            dp.arcTo(QRectF(cx - r_in, y + sw, r_in * 2, h - 2 * sw), -90, 180)
            dp.lineTo(x + w * 0.19, y + sw)
            dp.closeSubpath()
            out.addPath(dp)
        elif ch == "A":
            # Iconic Anurati A: razor-sharp single apex, clean diagonal right arm stopping for stencil gap, slanted foot
            s_w = v * 1.12
            def rx(yy: float) -> float:
                return 0.50 + 0.50 * yy
            # Left leg starts at exact apex (0.50, 0.0) and stays cleanly inside the right slope
            add_poly([(0.50, 0.0), (0.50, 0.0 + s_w * 0.90), (s_w, 1.0), (0.0, 1.0)])
            # Right upper leg starts at exact apex (0.50, 0.0) down to y=0.66
            add_poly([
                (0.50, 0.0),
                (rx(0.66), 0.66),
                (rx(0.66) - s_w, 0.66),
                (0.50 - s_w * 0.36, 0.14),
            ])
            # Disconnected bottom-right foot continuing the exact same slope from y=0.81 to y=1.0
            add_poly([
                (rx(0.81) - s_w, 0.81),
                (rx(0.81), 0.81),
                (rx(1.0), 1.0),
                (rx(1.0) - s_w, 1.0),
            ])
        elif ch == "Y":
            # Authentic Anurati Y: sweeping diagonal right-to-bottom-left stroke + short left arm meeting mid-stroke
            add_poly([(1.0 - v * 1.18, 0.0), (1.0, 0.0), (0.28, 1.0), (0.28 - v * 1.18, 1.0)])
            add_poly([(0.0, 0.0), (v * 1.18, 0.0), (0.56, 0.48), (0.43, 0.56)])
        elif ch == "M":
            # Bold geometric M with full-weight inner V (never pinched)
            add_poly([(0.0, 1.0), (0.0, 0.0), (v, 0.0), (v, 1.0)])
            add_poly([(1.0 - v, 1.0), (1.0 - v, 0.0), (1.0, 0.0), (1.0, 1.0)])
            add_poly([(0.0, 0.0), (v * 1.18, 0.0), (0.50 + v * 0.52, 0.54), (0.50, 0.68), (0.50 - v * 0.52, 0.54)])
            add_poly([(1.0 - v * 1.18, 0.0), (1.0, 0.0), (0.50 + v * 0.52, 0.54), (0.50, 0.68), (0.50 - v * 0.52, 0.54)])
        elif ch == "O":
            # Crisp hollow ring via QPainterPathStroker (immune to WindingFill!)
            ring = QPainterPath()
            ring.addEllipse(QRectF(x + pad, y + pad, max(2.0, w - sw), max(2.0, h - sw)))
            stroker = QPainterPathStroker()
            stroker.setWidth(sw)
            out.addPath(stroker.createStroke(ring))
        elif ch == "N":
            add_poly([(0.0, 0.0), (v, 0.0), (v, 1.0), (0.0, 1.0)])
            add_poly([(1.0 - v, 0.0), (1.0, 0.0), (1.0, 1.0), (1.0 - v, 1.0)])
            add_poly([(0.02, 0.0), (0.02 + v * 1.16, 0.0), (0.98, 1.0), (0.98 - v * 1.16, 1.0)])
        elif ch == "T":
            # Top bar with slight beveled left edge + detached centered stem
            add_poly([(0.0, 0.0), (1.0, 0.0), (1.0, t), (0.14, t)])
            gap_t = min(0.20, t * 0.92)
            add_poly([(0.50 - v * 0.50, t + gap_t), (0.50 + v * 0.50, t + gap_t), (0.50 + v * 0.50, 1.0), (0.50 - v * 0.50, 1.0)])
        elif ch == "U":
            # Seamless open U (continuous stroked path -> zero cracks)
            sp = QPainterPath()
            r = (w - sw) * 0.5
            sp.moveTo(x + pad, y)
            sp.lineTo(x + pad, y + h - pad - r)
            sp.arcTo(QRectF(x + pad, y + h - pad - 2 * r, w - sw, r * 2), 180, 180)
            sp.lineTo(x + w - pad, y)
            stroker = QPainterPathStroker()
            stroker.setWidth(sw)
            stroker.setCapStyle(Qt.PenCapStyle.FlatCap)
            stroker.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            out.addPath(stroker.createStroke(sp))
        elif ch == "E":
            # Iconic stemless Anurati E (three crisp horizontal bars)
            add_poly([(0.0, 0.0), (1.0, 0.0), (1.0, t), (0.16, t)])
            add_poly([(0.0, 0.50 - t * 0.5), (0.86, 0.50 - t * 0.5), (0.86, 0.50 + t * 0.5), (0.0, 0.50 + t * 0.5)])
            add_poly([(0.0, 1.0 - t), (1.0, 1.0 - t), (1.0, 1.0), (0.16, 1.0)])
        elif ch == "S":
            # Seamless continuous S stroked with QPainterPathStroker (zero cracks)
            sp = QPainterPath()
            r = max(4.0, (h - sw) * 0.25)
            sp.moveTo(x + w - sw * 0.15, y + pad)
            sp.lineTo(x + pad + r, y + pad)
            sp.arcTo(QRectF(x + pad, y + pad, r * 2, r * 2), 90, 180)
            sp.lineTo(x + w - pad - r, y + h * 0.5)
            sp.arcTo(QRectF(x + w - pad - r * 2, y + h * 0.5, r * 2, r * 2), 90, -180)
            sp.lineTo(x + sw * 0.15, y + h - pad)
            stroker = QPainterPathStroker()
            stroker.setWidth(sw)
            stroker.setCapStyle(Qt.PenCapStyle.FlatCap)
            stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            out.addPath(stroker.createStroke(sp))
        elif ch == "W":
            add_poly([(0.0, 0.0), (v * 0.98, 0.0), (0.28, 1.0), (0.17, 1.0)])
            add_poly([(0.17, 1.0), (0.45, 0.30), (0.55, 0.30), (0.28, 1.0)])
            add_poly([(0.45, 0.30), (0.55, 0.30), (0.83, 1.0), (0.72, 1.0)])
            add_poly([(1.0 - v * 0.98, 0.0), (1.0, 0.0), (0.83, 1.0), (0.72, 1.0)])
        elif ch == "H":
            add_poly([(0.0, 0.0), (v, 0.0), (v, 1.0), (0.0, 1.0)])
            add_poly([(1.0 - v, 0.0), (1.0, 0.0), (1.0, 1.0), (1.0 - v, 1.0)])
            add_poly([(v + 0.12, 0.50 - t * 0.5), (1.0 - v - 0.12, 0.50 - t * 0.5), (1.0 - v - 0.12, 0.50 + t * 0.5), (v + 0.12, 0.50 + t * 0.5)])
        else:
            f = QFont("Segoe UI", max(12, int(h * 0.9)), QFont.Weight.Bold)
            out.addText(x, y + h * 0.88, f, ch)

        return out

    @staticmethod
    def _glyph_width_ratio(ch: str) -> float:
        """Relative glyph width multiplier matching the Anurati reference proportions."""
        return {
            "I": 0.21,
            "F": 0.88,
            "R": 1.00,
            "D": 1.02,
            "A": 1.04,
            "Y": 1.04,
            "M": 1.18,
            "W": 1.24,
            "O": 1.04,
            "N": 1.02,
            "T": 0.94,
            "U": 0.96,
            "E": 0.90,
            "S": 0.92,
            "H": 0.98,
        }.get(ch, 0.96)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())

        word = self._weekday
        n = len(word)
        ch_h = 54.0
        base_w = ch_h
        spacing = 24.0 if n <= 6 else (18.0 if n <= 7 else (14.0 if n <= 8 else 11.0))
        sw = ch_h * 0.172  # chunky Anurati stroke weight (~9.3px at 54px height)

        ratios = [self._glyph_width_ratio(ch) for ch in word]
        total_w = sum(r * base_w for r in ratios) + (n - 1) * spacing
        if total_w > w - 24.0:
            scale = (w - 24.0) / total_w
            ch_h *= scale
            base_w *= scale
            spacing *= scale
            sw *= scale
            total_w = w - 24.0

        x0 = (w - total_w) * 0.5
        y0 = 10.0 + (54.0 - ch_h) * 0.5  # keep vertically balanced on long words

        # Combine the entire word into one unified QPainterPath -> ZERO overlapping shadow seams!
        word_path = QPainterPath()
        word_path.setFillRule(Qt.FillRule.WindingFill)
        cx = x0
        for ch, ratio in zip(word, ratios):
            cw = base_w * ratio
            word_path.addPath(self._build_glyph_path(ch, cx, y0, cw, ch_h, sw))
            cx += cw + spacing

        # Clean soft drop shadow + pure crisp white fill
        p.setPen(Qt.PenStyle.NoPen)
        p.save()
        p.translate(0.0, 2.0)
        p.setBrush(QColor(0, 0, 0, 82))
        p.drawPath(word_path.simplified())
        p.restore()
        p.setBrush(QColor(255, 255, 255, 250))
        p.drawPath(word_path)

        # Line 2: Tracked uppercase date with trailing period ("25 DECEMBER, 2026.")
        f_date = QFont("Segoe UI", 16, QFont.Weight.Bold)
        f_date.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.4)
        p.setFont(f_date)
        dr = QRectF(0, 10.0 + 54.0 + 26.0, w, 30.0)
        p.setPen(QColor(0, 0, 0, 95))
        p.drawText(dr.translated(0, 1.5), Qt.AlignmentFlag.AlignCenter, self._date_str)
        p.setPen(QColor(255, 255, 255, 248))
        p.drawText(dr, Qt.AlignmentFlag.AlignCenter, self._date_str)

        # Line 3: Centered dashed time ("- 23:37 -")
        f_time = QFont("Segoe UI", 16, QFont.Weight.Bold)
        f_time.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.0)
        p.setFont(f_time)
        tr = QRectF(0, 10.0 + 54.0 + 62.0, w, 28.0)
        p.setPen(QColor(0, 0, 0, 95))
        p.drawText(tr.translated(0, 1.5), Qt.AlignmentFlag.AlignCenter, self._time_str)
        p.setPen(QColor(255, 255, 255, 244))
        p.drawText(tr, Qt.AlignmentFlag.AlignCenter, self._time_str)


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
            "mond_clock": (540, 174),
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
        if config.type == "mond_clock":
            # Frameless transparent desktop typography (no glass card/border!)
            self.glass = None  # type: ignore[assignment]
            self.mond = MondClockWidget(self)
            outer.addWidget(self.mond)
            self._body = outer
        else:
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
        if config.type in ("clock", "mond_clock", "focus_ring"):
            self._timer.start()
            if config.type == "clock":
                self._update_clock()
            elif config.type == "mond_clock":
                self.mond.refresh()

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
        if self.glass is not None:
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
        elif self.config.type == "mond_clock":
            self.mond.refresh()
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
        if self.glass is None:
            menu.setStyleSheet(build_pill_stylesheet(self._settings.theme))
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
