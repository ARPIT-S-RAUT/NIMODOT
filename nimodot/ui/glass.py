"""Liquid Glass custom QPainter panel with specular rim, caustic band, cursor sheen & RGB border."""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from ..core.themes import GlassThemePalette, get_theme
from .animations import rgb_chroma_color


class LiquidGlassPanel(QWidget):
    """A high-craft rounded Liquid Glass surface usable anywhere in NIMODOT."""

    def __init__(
        self,
        parent: QWidget | None = None,
        radius: float = 24.0,
        opacity: float = 0.72,
        theme_id: str = "obsidian",
        enable_sheen: bool = True,
        enable_specular: bool = True,
        notch_top: bool = False,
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
        self._cursor_pos = QPointF(-1000, -1000)
        self._hovered = False
        self._rgb_phase = 0.0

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
    ) -> None:
        if theme_id is not None:
            self._theme = get_theme(theme_id)
            if self._theme.is_rgb:
                self._rgb_timer.start()
            else:
                self._rgb_timer.stop()
        if opacity is not None:
            self._opacity = max(0.25, min(0.96, opacity))
        if radius is not None:
            self._radius = radius
        if enable_sheen is not None:
            self._enable_sheen = enable_sheen
        if enable_specular is not None:
            self._enable_specular = enable_specular
        if notch_top is not None:
            self._notch_top = notch_top
        self.update()

    def current_accent(self) -> QColor:
        if self._theme.is_rgb:
            return rgb_chroma_color(self._rgb_phase, 0.85, 1.0)
        return QColor(self._theme.accent_hex)

    def _tick_rgb(self) -> None:
        self._rgb_phase = (time.monotonic() * 0.18) % 1.0
        self.update()

    def _panel_path(self, rect: QRectF, r: float) -> QPainterPath:
        path = QPainterPath()
        if not self._notch_top:
            path.addRoundedRect(rect, r, r)
            return path
        # Flat top edge, rounded bottom corners (Edge Notch style)
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        r = min(r, h * 0.5, w * 0.25)
        path.moveTo(x, y)
        path.lineTo(x + w, y)
        path.lineTo(x + w, y + h - r)
        path.quadTo(x + w, y + h, x + w - r, y + h)
        path.lineTo(x + r, y + h)
        path.quadTo(x, y + h, x, y + h - r)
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

        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        if rect.width() <= 2 or rect.height() <= 2:
            return

        path = self._panel_path(rect, self._radius)
        t = self._theme
        a_main = int(max(60, min(245, self._opacity * 255)))
        a_sec = int(max(45, min(230, self._opacity * 225)))

        # 1. Base frosted liquid gradient
        base_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        base_grad.setColorAt(0.0, QColor(*t.base_rgb, a_main))
        base_grad.setColorAt(1.0, QColor(*t.secondary_rgb, a_sec))
        painter.fillPath(path, base_grad)

        # Clip inner specular layers cleanly inside rounded shape
        painter.save()
        painter.setClipPath(path)

        # 2. Subtle top caustic light dome
        caustic_h = min(46.0, rect.height() * 0.45)
        caustic = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.top() + caustic_h)
        caustic_alpha = 115 if t.is_light else 36
        caustic.setColorAt(0.0, QColor(255, 255, 255, caustic_alpha))
        caustic.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), caustic_h), caustic)

        # 3. Soft corner accent ambient tint (especially rich on Gaming themes)
        accent = self.current_accent()
        accent.setAlpha(42 if self._hovered else 24)
        amb = QRadialGradient(QPointF(rect.right() - rect.width() * 0.15, rect.bottom() - rect.height() * 0.2), max(rect.width(), rect.height()) * 0.65)
        amb.setColorAt(0.0, accent)
        amb.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.fillRect(rect, amb)

        # 4. Cursor-tracking liquid specular sheen
        if self._enable_sheen and self._hovered and self._cursor_pos.x() >= 0:
            sr, sg, sb, sa = t.sheen_rgba
            if t.is_rgb:
                rc = rgb_chroma_color(self._rgb_phase + 0.15, 0.8, 1.0, sa)
            else:
                rc = QColor(sr, sg, sb, sa)
            rad = max(90.0, min(rect.width(), rect.height()) * 0.9)
            sheen = QRadialGradient(self._cursor_pos, rad)
            sheen.setColorAt(0.0, rc)
            sheen.setColorAt(1.0, QColor(rc.red(), rc.green(), rc.blue(), 0))
            painter.fillRect(rect, sheen)

        painter.restore()

        # 5. Outer specular refractive border (or RGB breathing rim!)
        if self._enable_specular:
            border_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            if t.is_rgb:
                c1 = rgb_chroma_color(self._rgb_phase, 0.9, 1.0, 210)
                c2 = rgb_chroma_color(self._rgb_phase + 0.35, 0.9, 1.0, 160)
                border_grad.setColorAt(0.0, c1)
                border_grad.setColorAt(1.0, c2)
            else:
                border_grad.setColorAt(0.0, QColor(*t.specular_top_rgba))
                border_grad.setColorAt(1.0, QColor(*t.specular_bottom_rgba))
            painter.setPen(QPen(border_grad, 1.35 if self._hovered else 1.1))
            painter.drawPath(path)

            # Fine inner highlight hairline
            inner_rect = rect.adjusted(1.2, 1.2, -1.2, -1.2)
            inner_path = self._panel_path(inner_rect, max(4.0, self._radius - 1.2))
            inner_grad = QLinearGradient(inner_rect.left(), inner_rect.top(), inner_rect.left(), inner_rect.bottom())
            inner_grad.setColorAt(0.0, QColor(255, 255, 255, 90 if t.is_light else 36))
            inner_grad.setColorAt(0.55, QColor(255, 255, 255, 0))
            painter.setPen(QPen(inner_grad, 0.8))
            painter.drawPath(inner_path)


def build_pill_stylesheet(theme_id: str) -> str:
    """Clean themed QSS helper for buttons, sliders, toggles, and scrollbars."""
    t = get_theme(theme_id)
    txt = t.text_primary
    sub = t.text_secondary
    acc = t.accent_hex
    chip_bg = f"rgba({t.chip_rgba[0]}, {t.chip_rgba[1]}, {t.chip_rgba[2]}, {t.chip_rgba[3]})"
    hover_bg = "rgba(0,0,0,28)" if t.is_light else "rgba(255,255,255,52)"
    pressed_bg = "rgba(0,0,0,46)" if t.is_light else "rgba(255,255,255,78)"
    border_col = "rgba(0,0,0,28)" if t.is_light else "rgba(255,255,255,44)"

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
            letter-spacing: 0.8px;
        }}
        QPushButton {{
            color: {txt};
            background: {chip_bg};
            border: 1px solid {border_col};
            border-radius: 12px;
            padding: 6px 12px;
            font-family: "Segoe UI Variable Text", "Segoe UI";
            font-size: 12px;
            font-weight: 600;
        }}
        QPushButton:hover {{
            background: {hover_bg};
            border: 1px solid {acc};
        }}
        QPushButton:pressed {{
            background: {pressed_bg};
        }}
        QPushButton[accent="true"] {{
            background: {acc};
            color: #08101E;
            border: 1px solid rgba(255,255,255,140);
        }}
        QPushButton[accent="true"]:hover {{
            background: {t.accent2_hex};
        }}
        QSlider::groove:horizontal {{
            height: 6px;
            border-radius: 3px;
            background: {chip_bg};
        }}
        QSlider::sub-page:horizontal {{
            background: {acc};
            border-radius: 3px;
        }}
        QSlider::handle:horizontal {{
            background: #FFFFFF;
            border: 2px solid {acc};
            width: 14px;
            height: 14px;
            margin: -5px 0;
            border-radius: 8px;
        }}
        QProgressBar {{
            border: none;
            border-radius: 3px;
            background: {chip_bg};
            height: 6px;
            text-align: center;
        }}
        QProgressBar::chunk {{
            border-radius: 3px;
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {acc}, stop:1 {t.accent2_hex});
        }}
        QLineEdit, QTextEdit {{
            color: {txt};
            background: {chip_bg};
            border: 1px solid {border_col};
            border-radius: 10px;
            padding: 6px 10px;
            selection-background-color: {acc};
            font-family: "Segoe UI Variable Text", "Segoe UI";
        }}
        QLineEdit:focus, QTextEdit:focus {{
            border: 1px solid {acc};
        }}
        QScrollArea {{
            background: transparent;
            border: none;
        }}
        QScrollBar:vertical {{
            background: transparent;
            width: 6px;
            margin: 2px;
        }}
        QScrollBar::handle:vertical {{
            background: {border_col};
            border-radius: 3px;
            min-height: 24px;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QCheckBox {{
            color: {txt};
            font-family: "Segoe UI Variable Text", "Segoe UI";
            font-size: 13px;
            spacing: 10px;
        }}
        QCheckBox::indicator {{
            width: 38px;
            height: 22px;
            border-radius: 11px;
            background: {chip_bg};
            border: 1px solid {border_col};
        }}
        QCheckBox::indicator:checked {{
            background: {acc};
            border: 1px solid rgba(255,255,255,150);
        }}
    """
