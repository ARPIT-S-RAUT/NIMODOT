"""Optical OLED Liquid Glass QPainter surface with concave top-edge notch ears & hairline rims."""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget

from ..core.themes import GlassThemePalette, get_theme
from .animations import rgb_chroma_color


class LiquidGlassPanel(QWidget):
    """Crisp OLED / optical Liquid Glass panel supporting flared concave top-edge notch ears."""

    EAR_W = 16.0  # Concave top-edge fillet width when notch_top=True

    def __init__(
        self,
        parent: QWidget | None = None,
        radius: float = 20.0,
        opacity: float = 0.90,
        theme_id: str = "obsidian",
        enable_sheen: bool = True,
        enable_specular: bool = True,
        notch_top: bool = False,
        pure_oled: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)

        self._radius = radius
        self._opacity = opacity
        self._theme: GlassThemePalette = get_theme(theme_id)
        self._enable_sheen = enable_sheen
        self._enable_specular = enable_specular
        self._notch_top = notch_top
        self._pure_oled = pure_oled
        self._cursor_pos = QPointF(-1000, -1000)
        self._hovered = False
        self._rgb_phase = 0.0
        self._dynamic_glow: QColor | None = None
        self._bg_pixmap: QPixmap | None = None
        self._bg_path: str = ""
        self._glass_dock_bar: bool = False

        self._rgb_timer = QTimer(self)
        self._rgb_timer.setInterval(50)
        self._rgb_timer.timeout.connect(self._tick_rgb)
        if self._theme.is_rgb:
            self._rgb_timer.start()

    def apply_style(
        self,
        theme_id: str | None = None,
        opacity: float | None = None,
        radius: float | None = None,
        enable_sheen: bool | None = None,
        enable_specular: bool | None = None,
        notch_top: bool | None = None,
        pure_oled: bool | None = None,
        glass_dock_bar: bool | None = None,
    ) -> None:
        if theme_id is not None:
            self._theme = get_theme(theme_id)
            if self._theme.is_rgb:
                self._rgb_timer.start()
            else:
                self._rgb_timer.stop()
        if opacity is not None:
            self._opacity = max(0.30, min(0.98, opacity))
        if radius is not None:
            self._radius = radius
        if enable_sheen is not None:
            self._enable_sheen = enable_sheen
        if enable_specular is not None:
            self._enable_specular = enable_specular
        if notch_top is not None:
            self._notch_top = notch_top
        if pure_oled is not None:
            self._pure_oled = pure_oled
        if glass_dock_bar is not None:
            self._glass_dock_bar = glass_dock_bar
        self.update()

    def set_background_image(self, path: str | None) -> None:
        """Sets an optional scenic wallpaper image rendered beneath a translucent glass scrim."""
        p_str = path or ""
        if p_str == self._bg_path:
            return
        self._bg_path = p_str
        if p_str:
            pm = QPixmap(p_str)
            self._bg_pixmap = pm if not pm.isNull() else None
        else:
            self._bg_pixmap = None
        self.update()

    def set_dynamic_glow(self, hex_color: str | None) -> None:
        """Sets an optional album-cover dominant glow color (pass None/empty to clear)."""
        if hex_color:
            c = QColor(hex_color)
            self._dynamic_glow = c if c.isValid() else None
        else:
            self._dynamic_glow = None
        self.update()

    def _tick_rgb(self) -> None:
        self._rgb_phase = (time.monotonic() * 0.16) % 1.0
        self.update()

    def _build_shape(self, rect: QRectF) -> QPainterPath:
        path = QPainterPath()
        if not self._notch_top:
            r = min(self._radius, rect.height() * 0.5, rect.width() * 0.5)
            path.addRoundedRect(rect, r, r)
            return path

        # Concave top-edge flared notch (identical silhouette refinement to flagship macOS/Windows notches)
        ew = min(self.EAR_W, rect.height() * 0.45, rect.width() * 0.08)
        r = min(self._radius, rect.height() * 0.55, (rect.width() - ew * 2) * 0.25)
        x0, y0 = rect.left(), rect.top()
        x1, y1 = rect.right(), rect.bottom()

        path.moveTo(x0, y0)
        path.cubicTo(x0 + ew * 0.55, y0, x0 + ew, y0 + ew * 0.40, x0 + ew, y0 + ew)
        path.lineTo(x0 + ew, y1 - r)
        path.quadTo(x0 + ew, y1, x0 + ew + r, y1)
        path.lineTo(x1 - ew - r, y1)
        path.quadTo(x1 - ew, y1, x1 - ew, y1 - r)
        path.lineTo(x1 - ew, y0 + ew)
        path.cubicTo(x1 - ew, y0 + ew * 0.40, x1 - ew * 0.55, y0, x1, y0)
        path.closeSubpath()
        return path

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._cursor_pos = QPointF(-1000, -1000)
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:
        self._cursor_pos = event.position()
        if self._enable_sheen:
            self.update()
        super().mouseMoveEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        top_pad = 0.0 if self._notch_top else 0.75
        rect = QRectF(self.rect()).adjusted(0.75, top_pad, -0.75, -0.75)
        if rect.width() <= 4 or rect.height() <= 4:
            return

        path = self._build_shape(rect)
        t = self._theme

        # True OLED pitch-black tint for classic Obsidian; rich dark base for themed/gaming modes
        if self._pure_oled and t.id == "obsidian":
            c_top = QColor(8, 9, 12, int(min(252, max(210, self._opacity * 255))))
            c_bot = QColor(4, 5, 7, int(min(252, max(215, self._opacity * 255))))
        else:
            a_top = int(max(120, min(248, self._opacity * 255)))
            a_bot = int(max(115, min(244, self._opacity * 245)))
            c_top = QColor(*t.base_rgb, a_top)
            c_bot = QColor(*t.secondary_rgb, a_bot)

        base_grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        base_grad.setColorAt(0.0, c_top)
        base_grad.setColorAt(1.0, c_bot)
        painter.fillPath(path, base_grad)

        # Inner subtle lighting layers
        painter.save()
        painter.setClipPath(path)

        # Optional scenic mountain background behind Settings Hub (frosted scrim keeps text crisp)
        if self._bg_pixmap is not None and not self._bg_pixmap.isNull():
            scaled = self._bg_pixmap.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = max(0, (scaled.width() - self.width()) // 2)
            sy = max(0, (scaled.height() - self.height()) // 2)
            painter.save()
            painter.setOpacity(0.36 if not t.is_light else 0.42)
            painter.drawPixmap(0, 0, scaled, sx, sy, self.width(), self.height())
            painter.restore()
            # Rich dark frosted veil so UI cards pop crisply over the landscape
            scrim = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            scrim.setColorAt(0.0, QColor(*t.base_rgb, 178))
            scrim.setColorAt(1.0, QColor(*t.secondary_rgb, 212))
            painter.fillRect(rect, scrim)

        # Optional Dot-Matrix texture (DOT MATRIX theme)
        if t.notch_bar_style == "dot_matrix":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 22))
            step = 10.0
            yy = rect.top() + 5.0
            while yy < rect.bottom():
                xx = rect.left() + 5.0
                while xx < rect.right():
                    painter.drawEllipse(QPointF(xx, yy), 0.9, 0.9)
                    xx += step
                yy += step

        # Optional Frutiger Aero / Prism top gloss reflection
        if t.notch_bar_style == "aero":
            gloss = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.top() + rect.height() * 0.45)
            gloss.setColorAt(0.0, QColor(255, 255, 255, 130))
            gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), rect.height() * 0.45), gloss)

        # Optional Aurora rainbow top accent stripe
        if t.notch_bar_style == "rainbow":
            rb = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.top())
            rb.setColorAt(0.0, QColor(34, 211, 238, 175))
            rb.setColorAt(0.35, QColor(168, 85, 247, 175))
            rb.setColorAt(0.7, QColor(236, 72, 153, 175))
            rb.setColorAt(1.0, QColor(249, 115, 22, 175))
            painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), 3.0), rb)

        # Delicate warm/accent/album-cover bottom edge reflection (subtle OLED glass depth)
        accent = self._dynamic_glow if self._dynamic_glow is not None else (
            rgb_chroma_color(self._rgb_phase, 0.85, 1.0) if t.is_rgb else QColor(t.accent_hex)
        )
        if self._dynamic_glow is not None:
            glow = QRadialGradient(QPointF(rect.center().x(), rect.bottom()), rect.width() * 0.72)
            glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 86))
            glow.setColorAt(0.55, QColor(accent.red(), accent.green(), accent.blue(), 26))
            glow.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            painter.fillRect(rect, glow)
        elif t.category == "Gaming" or t.is_rgb:
            glow = QRadialGradient(QPointF(rect.center().x(), rect.bottom()), rect.width() * 0.65)
            glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 46))
            glow.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            painter.fillRect(rect, glow)
        elif not t.is_light:
            # Ultra-subtle glass sheen at the lower edge like OpenPixel
            bot_glow = QLinearGradient(rect.left(), rect.bottom() - 28, rect.left(), rect.bottom())
            bot_glow.setColorAt(0.0, QColor(255, 255, 255, 0))
            bot_glow.setColorAt(1.0, QColor(255, 255, 255, 14))
            painter.fillRect(QRectF(rect.left(), rect.bottom() - 28, rect.width(), 28), bot_glow)

        # Subtle cursor-tracking specular sheen
        if self._enable_sheen and self._hovered and self._cursor_pos.x() >= 0:
            sheen_r = max(80.0, min(rect.width(), rect.height()) * 0.85)
            sheen = QRadialGradient(self._cursor_pos, sheen_r)
            sc = accent if (t.category == "Gaming" or t.is_rgb) else QColor(255, 255, 255)
            sheen.setColorAt(0.0, QColor(sc.red(), sc.green(), sc.blue(), 26 if not t.is_light else 65))
            sheen.setColorAt(1.0, QColor(sc.red(), sc.green(), sc.blue(), 0))
            painter.fillRect(rect, sheen)

        # Venu-inspired top indicator pill inside glass_dock style
        if self._glass_dock_bar and rect.height() > 54:
            pill_w = min(44.0, rect.width() * 0.08)
            pill_rect = QRectF(rect.center().x() - pill_w * 0.5, rect.top() + 5.5, pill_w, 3.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 160))
            painter.drawRoundedRect(pill_rect, 1.5, 1.5)

        painter.restore()

        # Razor-thin 1px hairline border
        if self._enable_specular:
            if self._dynamic_glow is not None:
                rim = QLinearGradient(rect.topLeft(), rect.bottomRight())
                rim.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 175))
                rim.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 70))
                painter.setPen(QPen(rim, 1.25))
            elif t.is_rgb:
                rim = QLinearGradient(rect.topLeft(), rect.bottomRight())
                rim.setColorAt(0.0, rgb_chroma_color(self._rgb_phase, 0.9, 1.0, 170))
                rim.setColorAt(1.0, rgb_chroma_color(self._rgb_phase + 0.35, 0.9, 1.0, 120))
                painter.setPen(QPen(rim, 1.05))
            elif t.category == "Gaming":
                rim = QLinearGradient(rect.topLeft(), rect.bottomRight())
                rim.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 135))
                rim.setColorAt(1.0, QColor(255, 255, 255, 34))
                painter.setPen(QPen(rim, 1.0))
            elif t.notch_bar_style == "outline":
                painter.setPen(QPen(QColor(*t.specular_top_rgba), 1.4))
            elif t.is_light:
                painter.setPen(QPen(QColor(255, 255, 255, 195), 1.0))
            else:
                # Ultra-refined OLED hairline border
                painter.setPen(QPen(QColor(255, 255, 255, 36 if self._hovered else 24), 1.0))
            painter.drawPath(path)


def build_pill_stylesheet(theme_id: str) -> str:
    t = get_theme(theme_id)
    txt = t.text_primary
    sub = "#858D9E" if not t.is_light else "#4B5563"
    acc = t.accent_hex
    chip = "rgba(255,255,255,14)" if not t.is_light else "rgba(0,0,0,12)"
    hover = "rgba(255,255,255,26)" if not t.is_light else "rgba(0,0,0,22)"
    border = "rgba(255,255,255,22)" if not t.is_light else "rgba(0,0,0,24)"

    return f"""
        QLabel {{
            color: {txt};
            background: transparent;
            font-family: "Segoe UI Variable Text", "Segoe UI";
        }}
        QLabel[role="muted"] {{
            color: {sub};
        }}
        QLabel[role="accent"] {{
            color: {acc};
            font-weight: 700;
            letter-spacing: 0.9px;
        }}
        QPushButton {{
            color: {txt};
            background: {chip};
            border: 1px solid {border};
            border-radius: 10px;
            padding: 6px 12px;
            font-family: "Segoe UI Variable Text", "Segoe UI";
            font-size: 11.5px;
            font-weight: 600;
        }}
        QPushButton:hover {{
            background: {hover};
            border: 1px solid rgba(255,255,255,48);
        }}
        QPushButton[accent="true"] {{
            background: #F2F4F8;
            color: #090B10;
            border: none;
        }}
        QPushButton[accent="true"]:hover {{
            background: #FFFFFF;
        }}
        QSlider::groove:horizontal {{
            height: 3px;
            border-radius: 1px;
            background: rgba(255,255,255,42);
        }}
        QSlider::sub-page:horizontal {{
            background: #F2F4F8;
            border-radius: 1px;
        }}
        QSlider::handle:horizontal {{
            background: #FFFFFF;
            width: 12px;
            height: 12px;
            margin: -5px 0;
            border-radius: 6px;
        }}
        QLineEdit, QTextEdit {{
            color: {txt};
            background: rgba(255,255,255,12);
            border: 1px solid {border};
            border-radius: 10px;
            padding: 7px 12px;
            selection-background-color: {acc};
            font-family: "Segoe UI Variable Text", "Segoe UI";
            font-size: 12px;
        }}
        QLineEdit:focus, QTextEdit:focus {{
            border: 1px solid rgba(255,255,255,70);
        }}
        QScrollArea {{
            background: transparent;
            border: none;
        }}
        QScrollBar:vertical {{
            background: transparent;
            width: 5px;
            margin: 2px;
        }}
        QScrollBar::handle:vertical {{
            background: rgba(255,255,255,42);
            border-radius: 2px;
            min-height: 24px;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
    """
