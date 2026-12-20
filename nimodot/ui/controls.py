"""Crisp monochrome vector icons, iOS/OLED pill toggles, segmented controls & flat sliders."""
from __future__ import annotations

import math

from PySide6.QtCore import Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSlider, QWidget


def draw_vector_icon(p: QPainter, name: str, rect: QRectF, color: QColor, stroke: float = 1.6) -> None:
    """Draws ultra-clean monochrome rounded vector icons — zero ugly OS emojis."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    cx, cy = rect.center().x(), rect.center().y()
    s = min(rect.width(), rect.height())
    r = s * 0.36
    pen = QPen(color, stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if name == "music":
        # Classic double-stem eighth notes
        p.drawLine(QPointF(cx - r * 0.35, cy + r * 0.52), QPointF(cx - r * 0.35, cy - r * 0.65))
        p.drawLine(QPointF(cx + r * 0.55, cy + r * 0.38), QPointF(cx + r * 0.55, cy - r * 0.80))
        p.drawLine(QPointF(cx - r * 0.35, cy - r * 0.65), QPointF(cx + r * 0.55, cy - r * 0.80))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(cx - r * 0.56, cy + r * 0.54), r * 0.25, r * 0.20)
        p.drawEllipse(QPointF(cx + r * 0.34, cy + r * 0.40), r * 0.25, r * 0.20)

    elif name == "play":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        tri = QPainterPath()
        tri.moveTo(cx - r * 0.42, cy - r * 0.62)
        tri.lineTo(cx + r * 0.65, cy)
        tri.lineTo(cx - r * 0.42, cy + r * 0.62)
        tri.closeSubpath()
        p.drawPath(tri)

    elif name == "pause":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        bw, bh = r * 0.34, r * 1.18
        p.drawRoundedRect(QRectF(cx - bw - r * 0.16, cy - bh / 2, bw, bh), bw / 2, bw / 2)
        p.drawRoundedRect(QRectF(cx + r * 0.16, cy - bh / 2, bw, bh), bw / 2, bw / 2)

    elif name == "prev":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        bar_w = r * 0.20
        p.drawRoundedRect(QRectF(cx - r * 0.72, cy - r * 0.56, bar_w, r * 1.12), bar_w / 2, bar_w / 2)
        tri = QPainterPath()
        tri.moveTo(cx + r * 0.65, cy - r * 0.55)
        tri.lineTo(cx - r * 0.34, cy)
        tri.lineTo(cx + r * 0.65, cy + r * 0.55)
        tri.closeSubpath()
        p.drawPath(tri)

    elif name == "next":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        bar_w = r * 0.20
        p.drawRoundedRect(QRectF(cx + r * 0.52, cy - r * 0.56, bar_w, r * 1.12), bar_w / 2, bar_w / 2)
        tri = QPainterPath()
        tri.moveTo(cx - r * 0.65, cy - r * 0.55)
        tri.lineTo(cx + r * 0.34, cy)
        tri.lineTo(cx - r * 0.65, cy + r * 0.55)
        tri.closeSubpath()
        p.drawPath(tri)

    elif name in ("fps", "gauge"):
        # Speedometer arc + needle
        arc_r = r * 0.88
        arc_rect = QRectF(cx - arc_r, cy - arc_r * 0.75, arc_r * 2, arc_r * 2)
        p.drawArc(arc_rect, 210 * 16, -240 * 16)
        p.drawLine(QPointF(cx, cy + arc_r * 0.22), QPointF(cx + r * 0.45, cy - r * 0.28))
        p.setBrush(color)
        p.drawEllipse(QPointF(cx, cy + arc_r * 0.22), stroke * 0.9, stroke * 0.9)

    elif name == "focus" or name == "timer":
        p.drawEllipse(QPointF(cx, cy + r * 0.08), r * 0.78, r * 0.78)
        p.drawLine(QPointF(cx, cy + r * 0.08), QPointF(cx, cy - r * 0.38))
        p.drawLine(QPointF(cx, cy + r * 0.08), QPointF(cx + r * 0.32, cy + r * 0.22))
        p.drawLine(QPointF(cx - r * 0.26, cy - r * 0.86), QPointF(cx + r * 0.26, cy - r * 0.86))

    elif name == "shelf" or name == "folder":
        path = QPainterPath()
        path.moveTo(cx - r * 0.88, cy - r * 0.52)
        path.lineTo(cx - r * 0.20, cy - r * 0.52)
        path.lineTo(cx, cy - r * 0.28)
        path.lineTo(cx + r * 0.88, cy - r * 0.28)
        path.lineTo(cx + r * 0.88, cy + r * 0.65)
        path.lineTo(cx - r * 0.88, cy + r * 0.65)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "system" or name == "cpu":
        box = QRectF(cx - r * 0.56, cy - r * 0.56, r * 1.12, r * 1.12)
        p.drawRoundedRect(box, r * 0.2, r * 0.2)
        p.drawRect(QRectF(cx - r * 0.22, cy - r * 0.22, r * 0.44, r * 0.44))
        for off in (-0.28, 0.28):
            p.drawLine(QPointF(cx + off * r, cy - r * 0.56), QPointF(cx + off * r, cy - r * 0.86))
            p.drawLine(QPointF(cx + off * r, cy + r * 0.56), QPointF(cx + off * r, cy + r * 0.86))
            p.drawLine(QPointF(cx - r * 0.56, cy + off * r), QPointF(cx - r * 0.86, cy + off * r))
            p.drawLine(QPointF(cx + r * 0.56, cy + off * r), QPointF(cx + r * 0.86, cy + off * r))

    elif name == "settings":
        p.drawEllipse(QPointF(cx, cy), r * 0.34, r * 0.34)
        p.drawEllipse(QPointF(cx, cy), r * 0.72, r * 0.72)
        for i in range(6):
            ang = i * math.pi / 3
            p.drawLine(
                QPointF(cx + math.cos(ang) * r * 0.72, cy + math.sin(ang) * r * 0.72),
                QPointF(cx + math.cos(ang) * r * 0.96, cy + math.sin(ang) * r * 0.96),
            )

    elif name == "volume":
        path = QPainterPath()
        path.moveTo(cx - r * 0.72, cy - r * 0.26)
        path.lineTo(cx - r * 0.32, cy - r * 0.26)
        path.lineTo(cx + r * 0.14, cy - r * 0.62)
        path.lineTo(cx + r * 0.14, cy + r * 0.62)
        path.lineTo(cx - r * 0.32, cy + r * 0.26)
        path.lineTo(cx - r * 0.72, cy + r * 0.26)
        path.closeSubpath()
        p.drawPath(path)
        p.drawArc(QRectF(cx + r * 0.18, cy - r * 0.36, r * 0.42, r * 0.72), -55 * 16, 110 * 16)
        p.drawArc(QRectF(cx + r * 0.22, cy - r * 0.62, r * 0.68, r * 1.24), -55 * 16, 110 * 16)

    elif name == "mute":
        path = QPainterPath()
        path.moveTo(cx - r * 0.72, cy - r * 0.26)
        path.lineTo(cx - r * 0.32, cy - r * 0.26)
        path.lineTo(cx + r * 0.14, cy - r * 0.62)
        path.lineTo(cx + r * 0.14, cy + r * 0.62)
        path.lineTo(cx - r * 0.32, cy + r * 0.26)
        path.lineTo(cx - r * 0.72, cy + r * 0.26)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(cx + r * 0.38, cy - r * 0.26), QPointF(cx + r * 0.80, cy + r * 0.26))
        p.drawLine(QPointF(cx + r * 0.80, cy - r * 0.26), QPointF(cx + r * 0.38, cy + r * 0.26))

    elif name == "search":
        p.drawEllipse(QPointF(cx - r * 0.16, cy - r * 0.16), r * 0.56, r * 0.56)
        p.drawLine(QPointF(cx + r * 0.24, cy + r * 0.24), QPointF(cx + r * 0.78, cy + r * 0.78))

    elif name == "start" or name == "grid":
        gap = r * 0.16
        cell = r * 0.62
        for dx in (-cell - gap / 2, gap / 2):
            for dy in (-cell - gap / 2, gap / 2):
                p.drawRoundedRect(QRectF(cx + dx, cy + dy, cell, cell), r * 0.15, r * 0.15)

    elif name == "terminal":
        box = QRectF(cx - r * 0.86, cy - r * 0.64, r * 1.72, r * 1.28)
        p.drawRoundedRect(box, r * 0.22, r * 0.22)
        p.drawLine(QPointF(cx - r * 0.45, cy - r * 0.20), QPointF(cx - r * 0.12, cy + r * 0.04))
        p.drawLine(QPointF(cx - r * 0.45, cy + r * 0.28), QPointF(cx - r * 0.12, cy + r * 0.04))
        p.drawLine(QPointF(cx + r * 0.06, cy + r * 0.28), QPointF(cx + r * 0.46, cy + r * 0.28))

    elif name == "browser":
        p.drawEllipse(QPointF(cx, cy), r * 0.82, r * 0.82)
        p.drawEllipse(QPointF(cx, cy), r * 0.36, r * 0.82)
        p.drawLine(QPointF(cx - r * 0.82, cy), QPointF(cx + r * 0.82, cy))

    elif name == "note":
        box = QRectF(cx - r * 0.64, cy - r * 0.78, r * 1.28, r * 1.56)
        p.drawRoundedRect(box, r * 0.2, r * 0.2)
        for yoff in (-0.30, 0.04, 0.36):
            p.drawLine(QPointF(cx - r * 0.32, cy + r * yoff), QPointF(cx + r * 0.32, cy + r * yoff))

    elif name == "chevron_up":
        p.drawLine(QPointF(cx - r * 0.56, cy + r * 0.22), QPointF(cx, cy - r * 0.32))
        p.drawLine(QPointF(cx, cy - r * 0.32), QPointF(cx + r * 0.56, cy + r * 0.22))

    elif name == "close":
        p.drawLine(QPointF(cx - r * 0.52, cy - r * 0.52), QPointF(cx + r * 0.52, cy + r * 0.52))
        p.drawLine(QPointF(cx + r * 0.52, cy - r * 0.52), QPointF(cx - r * 0.52, cy + r * 0.52))

    elif name == "sliders":
        for idx, (yoff, dotx) in enumerate(((-0.5, -0.3), (0.0, 0.35), (0.5, -0.15))):
            y = cy + yoff * r
            p.drawLine(QPointF(cx - r * 0.82, y), QPointF(cx + r * 0.82, y))
            p.setBrush(color)
            p.drawEllipse(QPointF(cx + dotx * r, y), r * 0.20, r * 0.20)
            p.setBrush(Qt.BrushStyle.NoBrush)

    elif name == "palette":
        p.drawEllipse(QPointF(cx, cy), r * 0.80, r * 0.80)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        for dx, dy in ((-0.28, -0.24), (0.28, -0.24), (-0.34, 0.20), (0.22, 0.28)):
            p.drawEllipse(QPointF(cx + dx * r, cy + dy * r), r * 0.14, r * 0.14)

    elif name == "notch":
        p.drawRoundedRect(QRectF(cx - r * 0.88, cy - r * 0.44, r * 1.76, r * 0.88), r * 0.44, r * 0.44)

    elif name == "dock":
        p.drawRoundedRect(QRectF(cx - r * 0.88, cy + r * 0.10, r * 1.76, r * 0.60), r * 0.24, r * 0.24)
        for dx in (-0.44, 0.0, 0.44):
            p.setBrush(color)
            p.drawEllipse(QPointF(cx + dx * r, cy + r * 0.40), r * 0.10, r * 0.10)

    elif name == "bot":
        p.drawRoundedRect(QRectF(cx - r * 0.78, cy - r * 0.56, r * 1.56, r * 1.12), r * 0.48, r * 0.48)
        p.drawArc(QRectF(cx - r * 0.48, cy - r * 0.12, r * 0.36, r * 0.32), 0, 180 * 16)
        p.drawArc(QRectF(cx + r * 0.12, cy - r * 0.12, r * 0.36, r * 0.32), 0, 180 * 16)

    elif name == "api":
        p.drawLine(QPointF(cx - r * 0.32, cy - r * 0.52), QPointF(cx - r * 0.82, cy))
        p.drawLine(QPointF(cx - r * 0.82, cy), QPointF(cx - r * 0.32, cy + r * 0.52))
        p.drawLine(QPointF(cx + r * 0.32, cy - r * 0.52), QPointF(cx + r * 0.82, cy))
        p.drawLine(QPointF(cx + r * 0.82, cy), QPointF(cx + r * 0.32, cy + r * 0.52))
        p.drawLine(QPointF(cx + r * 0.14, cy - r * 0.62), QPointF(cx - r * 0.14, cy + r * 0.62))

    elif name == "desktop":
        p.drawRoundedRect(QRectF(cx - r * 0.86, cy - r * 0.62, r * 1.72, r * 1.06), r * 0.18, r * 0.18)
        p.drawLine(QPointF(cx - r * 0.38, cy + r * 0.72), QPointF(cx + r * 0.38, cy + r * 0.72))
        p.drawLine(QPointF(cx, cy + r * 0.44), QPointF(cx, cy + r * 0.72))

    elif name == "info":
        p.drawEllipse(QPointF(cx, cy), r * 0.80, r * 0.80)
        p.drawLine(QPointF(cx, cy - r * 0.08), QPointF(cx, cy + r * 0.42))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(cx, cy - r * 0.36), r * 0.12, r * 0.12)

    elif name == "plus":
        p.drawLine(QPointF(cx - r * 0.52, cy), QPointF(cx + r * 0.52, cy))
        p.drawLine(QPointF(cx, cy - r * 0.52), QPointF(cx, cy + r * 0.52))

    elif name == "minus":
        p.drawLine(QPointF(cx - r * 0.52, cy), QPointF(cx + r * 0.52, cy))

    elif name == "loop":
        p.drawRoundedRect(QRectF(cx - r * 0.72, cy - r * 0.46, r * 1.44, r * 0.92), r * 0.40, r * 0.40)

    elif name == "sparkles":
        p.drawLine(QPointF(cx, cy - r * 0.82), QPointF(cx, cy + r * 0.82))
        p.drawLine(QPointF(cx - r * 0.82, cy), QPointF(cx + r * 0.82, cy))

    elif name == "wifi":
        p.drawArc(QRectF(cx - r * 0.90, cy - r * 0.50, r * 1.80, r * 1.60), 40 * 16, 100 * 16)
        p.drawArc(QRectF(cx - r * 0.58, cy - r * 0.18, r * 1.16, r * 1.12), 40 * 16, 100 * 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(cx, cy + r * 0.52), r * 0.16, r * 0.16)

    elif name == "bluetooth":
        path = QPainterPath()
        path.moveTo(cx - r * 0.36, cy - r * 0.32)
        path.lineTo(cx + r * 0.44, cy + r * 0.36)
        path.lineTo(cx, cy + r * 0.80)
        path.lineTo(cx, cy - r * 0.80)
        path.lineTo(cx + r * 0.44, cy - r * 0.36)
        path.lineTo(cx - r * 0.36, cy + r * 0.32)
        p.drawPath(path)

    elif name == "airplane":
        p.drawLine(QPointF(cx - r * 0.80, cy + r * 0.12), QPointF(cx + r * 0.80, cy - r * 0.32))
        p.drawLine(QPointF(cx - r * 0.10, cy - r * 0.08), QPointF(cx - r * 0.48, cy - r * 0.66))
        p.drawLine(QPointF(cx - r * 0.02, cy + r * 0.08), QPointF(cx + r * 0.28, cy + r * 0.68))

    elif name == "moon":
        p.drawArc(QRectF(cx - r * 0.72, cy - r * 0.72, r * 1.44, r * 1.44), 55 * 16, 230 * 16)
        p.drawArc(QRectF(cx - r * 0.32, cy - r * 0.78, r * 1.24, r * 1.24), 100 * 16, 155 * 16)

    elif name == "sun":
        p.drawEllipse(QPointF(cx, cy), r * 0.38, r * 0.38)
        for i in range(8):
            ang = i * math.pi / 4
            p.drawLine(
                QPointF(cx + math.cos(ang) * r * 0.60, cy + math.sin(ang) * r * 0.60),
                QPointF(cx + math.cos(ang) * r * 0.86, cy + math.sin(ang) * r * 0.86),
            )

    elif name == "lock":
        p.drawRoundedRect(QRectF(cx - r * 0.60, cy - r * 0.06, r * 1.20, r * 0.86), r * 0.20, r * 0.20)
        p.drawArc(QRectF(cx - r * 0.38, cy - r * 0.72, r * 0.76, r * 0.82), 0, 180 * 16)

    elif name == "battery":
        p.drawRoundedRect(QRectF(cx - r * 0.82, cy - r * 0.44, r * 1.48, r * 0.88), r * 0.18, r * 0.18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(cx + r * 0.70, cy - r * 0.20, r * 0.20, r * 0.40), r * 0.08, r * 0.08)
        p.drawRoundedRect(QRectF(cx - r * 0.64, cy - r * 0.26, r * 0.90, r * 0.52), r * 0.08, r * 0.08)

    elif name == "taskmgr":
        path = QPainterPath()
        path.moveTo(cx - r * 0.82, cy + r * 0.18)
        path.lineTo(cx - r * 0.36, cy + r * 0.18)
        path.lineTo(cx - r * 0.14, cy - r * 0.52)
        path.lineTo(cx + r * 0.16, cy + r * 0.58)
        path.lineTo(cx + r * 0.38, cy + r * 0.18)
        path.lineTo(cx + r * 0.82, cy + r * 0.18)
        p.drawPath(path)

    elif name == "camera":
        p.drawRoundedRect(QRectF(cx - r * 0.84, cy - r * 0.44, r * 1.68, r * 1.12), r * 0.22, r * 0.22)
        p.drawEllipse(QPointF(cx, cy + r * 0.12), r * 0.34, r * 0.34)
        p.drawLine(QPointF(cx - r * 0.34, cy - r * 0.44), QPointF(cx - r * 0.18, cy - r * 0.72))
        p.drawLine(QPointF(cx - r * 0.18, cy - r * 0.72), QPointF(cx + r * 0.18, cy - r * 0.72))
        p.drawLine(QPointF(cx + r * 0.18, cy - r * 0.72), QPointF(cx + r * 0.34, cy - r * 0.44))

    elif name == "record":
        p.drawEllipse(QPointF(cx, cy), r * 0.78, r * 0.78)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(cx, cy), r * 0.38, r * 0.38)

    elif name == "discord":
        # Minimal rounded game-controller/mask silhouette for Discord
        body = QPainterPath()
        body.addRoundedRect(QRectF(cx - r * 0.86, cy - r * 0.56, r * 1.72, r * 1.12), r * 0.46, r * 0.46)
        p.drawPath(body)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(cx - r * 0.32, cy - r * 0.02), r * 0.18, r * 0.22)
        p.drawEllipse(QPointF(cx + r * 0.32, cy - r * 0.02), r * 0.18, r * 0.22)

    elif name == "mic":
        p.drawRoundedRect(QRectF(cx - r * 0.30, cy - r * 0.78, r * 0.60, r * 0.96), r * 0.30, r * 0.30)
        p.drawArc(QRectF(cx - r * 0.58, cy - r * 0.30, r * 1.16, r * 0.88), 0, -180 * 16)
        p.drawLine(QPointF(cx, cy + r * 0.58), QPointF(cx, cy + r * 0.88))

    elif name == "mic_off":
        p.drawRoundedRect(QRectF(cx - r * 0.30, cy - r * 0.78, r * 0.60, r * 0.96), r * 0.30, r * 0.30)
        p.drawArc(QRectF(cx - r * 0.58, cy - r * 0.30, r * 1.16, r * 0.88), 0, -180 * 16)
        p.drawLine(QPointF(cx - r * 0.74, cy - r * 0.74), QPointF(cx + r * 0.74, cy + r * 0.74))

    elif name == "headset":
        p.drawArc(QRectF(cx - r * 0.76, cy - r * 0.72, r * 1.52, r * 1.44), 0, 180 * 16)
        p.drawRoundedRect(QRectF(cx - r * 0.84, cy - r * 0.02, r * 0.34, r * 0.64), r * 0.14, r * 0.14)
        p.drawRoundedRect(QRectF(cx + r * 0.50, cy - r * 0.02, r * 0.34, r * 0.64), r * 0.14, r * 0.14)

    elif name == "headset_off":
        p.drawArc(QRectF(cx - r * 0.76, cy - r * 0.72, r * 1.52, r * 1.44), 0, 180 * 16)
        p.drawRoundedRect(QRectF(cx - r * 0.84, cy - r * 0.02, r * 0.34, r * 0.64), r * 0.14, r * 0.14)
        p.drawRoundedRect(QRectF(cx + r * 0.50, cy - r * 0.02, r * 0.34, r * 0.64), r * 0.14, r * 0.14)
        p.drawLine(QPointF(cx - r * 0.78, cy - r * 0.78), QPointF(cx + r * 0.78, cy + r * 0.78))

    elif name == "wallpaper":
        p.drawRoundedRect(QRectF(cx - r * 0.84, cy - r * 0.64, r * 1.68, r * 1.28), r * 0.20, r * 0.20)
        p.drawLine(QPointF(cx - r * 0.72, cy + r * 0.42), QPointF(cx - r * 0.20, cy - r * 0.08))
        p.drawLine(QPointF(cx - r * 0.20, cy - r * 0.08), QPointF(cx + r * 0.18, cy + r * 0.28))
        p.drawLine(QPointF(cx + r * 0.18, cy + r * 0.28), QPointF(cx + r * 0.46, cy + r * 0.04))
        p.drawLine(QPointF(cx + r * 0.46, cy + r * 0.04), QPointF(cx + r * 0.74, cy + r * 0.42))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(cx + r * 0.38, cy - r * 0.28), r * 0.14, r * 0.14)

    elif name == "chevron_left":
        p.drawLine(QPointF(cx + r * 0.24, cy - r * 0.52), QPointF(cx - r * 0.28, cy))
        p.drawLine(QPointF(cx - r * 0.28, cy), QPointF(cx + r * 0.24, cy + r * 0.52))

    elif name == "refresh":
        p.drawArc(QRectF(cx - r * 0.70, cy - r * 0.70, r * 1.40, r * 1.40), 30 * 16, 285 * 16)
        p.drawLine(QPointF(cx + r * 0.62, cy - r * 0.36), QPointF(cx + r * 0.76, cy + r * 0.02))
        p.drawLine(QPointF(cx + r * 0.62, cy - r * 0.36), QPointF(cx + r * 0.24, cy - r * 0.34))

    elif name == "sliders":
        for dy, kx in ((-0.46, 0.28), (0.0, -0.25), (0.46, 0.16)):
            p.drawLine(QPointF(cx - r * 0.80, cy + dy * r), QPointF(cx + r * 0.80, cy + dy * r))
            p.setBrush(color)
            p.drawEllipse(QPointF(cx + kx * r, cy + dy * r), r * 0.20, r * 0.20)
            p.setBrush(Qt.BrushStyle.NoBrush)

    elif name == "clipboard":
        p.drawRoundedRect(QRectF(cx - r * 0.66, cy - r * 0.62, r * 1.32, r * 1.48), r * 0.20, r * 0.20)
        p.drawRoundedRect(QRectF(cx - r * 0.32, cy - r * 0.86, r * 0.64, r * 0.34), r * 0.12, r * 0.12)
        p.drawLine(QPointF(cx - r * 0.34, cy - r * 0.06), QPointF(cx + r * 0.34, cy - r * 0.06))
        p.drawLine(QPointF(cx - r * 0.34, cy + r * 0.34), QPointF(cx + r * 0.20, cy + r * 0.34))

    elif name == "pin":
        p.drawLine(QPointF(cx - r * 0.42, cy - r * 0.66), QPointF(cx + r * 0.42, cy - r * 0.66))
        p.drawLine(QPointF(cx - r * 0.28, cy - r * 0.66), QPointF(cx - r * 0.42, cy + r * 0.06))
        p.drawLine(QPointF(cx + r * 0.28, cy - r * 0.66), QPointF(cx + r * 0.42, cy + r * 0.06))
        p.drawLine(QPointF(cx - r * 0.62, cy + r * 0.06), QPointF(cx + r * 0.62, cy + r * 0.06))
        p.drawLine(QPointF(cx, cy + r * 0.06), QPointF(cx, cy + r * 0.84))

    elif name == "wifi":
        p.drawArc(QRectF(cx - r * 0.90, cy - r * 0.45, r * 1.80, r * 1.50), 40 * 16, 100 * 16)
        p.drawArc(QRectF(cx - r * 0.56, cy - r * 0.12, r * 1.12, r * 0.96), 40 * 16, 100 * 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(cx, cy + r * 0.48), r * 0.16, r * 0.16)

    elif name == "power":
        p.drawArc(QRectF(cx - r * 0.72, cy - r * 0.58, r * 1.44, r * 1.44), 130 * 16, 280 * 16)
        p.drawLine(QPointF(cx, cy - r * 0.84), QPointF(cx, cy - r * 0.14))

    elif name == "gamepad":
        p.drawRoundedRect(QRectF(cx - r * 0.88, cy - r * 0.48, r * 1.76, r * 0.96), r * 0.42, r * 0.42)
        p.drawLine(QPointF(cx - r * 0.50, cy), QPointF(cx - r * 0.18, cy))
        p.drawLine(QPointF(cx - r * 0.34, cy - r * 0.16), QPointF(cx - r * 0.34, cy + r * 0.16))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(cx + r * 0.32, cy - r * 0.12), r * 0.10, r * 0.10)
        p.drawEllipse(QPointF(cx + r * 0.50, cy + r * 0.10), r * 0.10, r * 0.10)

    p.restore()


class VectorIconButton(QPushButton):
    """Minimal OLED icon button with crisp vector glyph & optional active dot indicator."""

    def __init__(
        self,
        icon_name: str,
        size: int = 28,
        icon_size: int = 16,
        color: str = "#FFFFFF",
        hover_bg: str = "rgba(255,255,255,22)",
        fill_bg: str = "transparent",
        radius: int = 14,
        show_active_dot: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._icon_size = icon_size
        self._color = QColor(color)
        self._hover_bg = hover_bg
        self._fill_bg = fill_bg
        self._radius = radius
        self._hovered = False
        self._active = False
        self._show_active_dot = show_active_dot
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("border: none; background: transparent; padding: 0;")

    def set_icon(self, name: str, color: str | None = None) -> None:
        self._icon_name = name
        if color:
            self._color = QColor(color)
        self.update()

    def set_active(self, active: bool) -> None:
        self._active = active
        self.update()

    def set_colors(self, icon_color: str, fill_bg: str | None = None, hover_bg: str | None = None) -> None:
        self._color = QColor(icon_color)
        if fill_bg is not None:
            self._fill_bg = fill_bg
        if hover_bg is not None:
            self._hover_bg = hover_bg
        self.update()

    def enterEvent(self, e) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())

        bg_str = self._hover_bg if self._hovered else self._fill_bg
        if bg_str != "transparent":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_parse_css_color(bg_str))
            p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), self._radius, self._radius)

        col = QColor(self._color)
        if not self._active and self._show_active_dot and not self._hovered:
            col.setAlpha(155)
        ir = QRectF(
            (rect.width() - self._icon_size) / 2,
            (rect.height() - self._icon_size) / 2 - (1.5 if self._show_active_dot else 0),
            self._icon_size,
            self._icon_size,
        )
        draw_vector_icon(p, self._icon_name, ir, col, stroke=1.6)

        if self._show_active_dot and self._active:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QPointF(rect.width() / 2, rect.height() - 3.5), 1.8, 1.8)


class ToggleSwitch(QWidget):
    """Smooth animated OLED white pill toggle switch with sliding circular knob."""

    toggled = Signal(bool)

    def __init__(self, checked: bool = False, accent_on: str = "#F5F7FA", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(44, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._checked = checked
        self._pos = 1.0 if checked else 0.0
        self._accent_on = QColor(accent_on)
        self._is_light = False
        self._anim = QPropertyAnimation(self, b"knobPos", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def get_knob_pos(self) -> float:
        return self._pos

    def set_knob_pos(self, val: float) -> None:
        self._pos = val
        self.update()

    knobPos = Property(float, get_knob_pos, set_knob_pos)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool, animate: bool = False) -> None:
        self._checked = checked
        target = 1.0 if checked else 0.0
        if animate:
            self._anim.stop()
            self._anim.setStartValue(self._pos)
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self._pos = target
            self.update()

    def set_accent(self, color_hex: str) -> None:
        self._accent_on = QColor(color_hex)
        self.update()

    def set_light_mode(self, is_light: bool) -> None:
        self._is_light = is_light
        self.update()

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked, animate=True)
            self.toggled.emit(self._checked)
            e.accept()
            return
        super().mousePressEvent(e)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        r = rect.height() / 2.0

        # Track interpolation (high contrast in both light & dark themes)
        if self._is_light:
            off_col = QColor(180, 186, 198)
            on_col = QColor("#111827")
            t = self._pos
            border_col = QColor(0, 0, 0, 55)
            knob_col = QColor(255, 255, 255)
        else:
            off_col = QColor(34, 36, 44)
            on_col = self._accent_on
            t = self._pos
            border_col = QColor(255, 255, 255, int(36 + 80 * t))
            knob_col = QColor(
                int(215 + (14 - 215) * t),
                int(220 + (16 - 220) * t),
                int(230 + (22 - 230) * t),
            )
        track = QColor(
            int(off_col.red() + (on_col.red() - off_col.red()) * t),
            int(off_col.green() + (on_col.green() - off_col.green()) * t),
            int(off_col.blue() + (on_col.blue() - off_col.blue()) * t),
        )
        p.setBrush(track)
        p.setPen(QPen(border_col, 1.0))
        p.drawRoundedRect(rect, r, r)

        # Circular sliding thumb
        pad = 3.0
        diam = rect.height() - pad * 2
        x = rect.left() + pad + t * (rect.width() - pad * 2 - diam)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(knob_col)
        p.drawEllipse(QRectF(x, rect.top() + pad, diam, diam))


class SegmentedControl(QWidget):
    """Crisp OLED / light-adaptive segmented pill selector."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], active: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._options = options
        self._active = active or (options[0][0] if options else "")
        self._pill_rect = QRectF()
        self._hover_idx = -1
        self._is_light = False
        self.setFixedHeight(32)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_light_mode(self, is_light: bool) -> None:
        self._is_light = is_light
        self.update()

    def set_active(self, key: str) -> None:
        self._active = key
        self.update()

    def current(self) -> str:
        return self._active

    def mouseMoveEvent(self, e) -> None:
        w = self.width() / max(1, len(self._options))
        self._hover_idx = int(e.position().x() // w)
        self.update()

    def leaveEvent(self, e) -> None:
        self._hover_idx = -1
        self.update()

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and self._options:
            w = self.width() / len(self._options)
            idx = max(0, min(len(self._options) - 1, int(e.position().x() // w)))
            key = self._options[idx][0]
            if key != self._active:
                self._active = key
                self.update()
                self.changed.emit(key)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        r = rect.height() / 2.0

        if self._is_light:
            p.setBrush(QColor(0, 0, 0, 20))
            p.setPen(QPen(QColor(0, 0, 0, 42), 1.0))
        else:
            p.setBrush(QColor(22, 24, 30, 230))
            p.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
        p.drawRoundedRect(rect, r, r)

        n = max(1, len(self._options))
        seg_w = (rect.width() - 4.0) / n
        p.setFont(QFont("Segoe UI Variable Text", 9, QFont.Weight.DemiBold))

        for i, (key, label) in enumerate(self._options):
            sr = QRectF(rect.left() + 2.0 + i * seg_w, rect.top() + 2.0, seg_w, rect.height() - 4.0)
            if key == self._active:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#111827") if self._is_light else QColor("#F2F4F8"))
                p.drawRoundedRect(sr, sr.height() / 2.0, sr.height() / 2.0)
                p.setPen(QColor("#FFFFFF") if self._is_light else QColor("#0B0D12"))
            else:
                if i == self._hover_idx:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(0, 0, 0, 18) if self._is_light else QColor(255, 255, 255, 18))
                    p.drawRoundedRect(sr, sr.height() / 2.0, sr.height() / 2.0)
                p.setPen(QColor("#334155") if self._is_light else QColor("#A3AAB8"))
            p.drawText(sr, Qt.AlignmentFlag.AlignCenter, label)


class SettingRow(QWidget):
    """Clean horizontal theme-adaptive setting row with title, subtle caption, and right control."""

    def __init__(self, title: str, subtitle: str, control: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 10, 0, 10)
        row.setSpacing(16)

        from PySide6.QtWidgets import QVBoxLayout

        txt = QVBoxLayout()
        txt.setSpacing(1)
        t = QLabel(title)
        t.setProperty("role", "row_title")
        t.setFont(QFont("Segoe UI Variable Text", 10, QFont.Weight.DemiBold))
        txt.addWidget(t)
        if subtitle:
            s = QLabel(subtitle)
            s.setProperty("role", "muted")
            s.setFont(QFont("Segoe UI Variable Text", 8))
            txt.addWidget(s)
        row.addLayout(txt, 1)
        row.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)


def _parse_css_color(s: str) -> QColor:
    if s.startswith("rgba(") and s.endswith(")"):
        parts = [float(x.strip()) for x in s[5:-1].split(",")]
        return QColor(int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]))
    return QColor(s)
