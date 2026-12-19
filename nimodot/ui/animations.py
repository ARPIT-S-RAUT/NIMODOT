"""Reusable Qt animation utilities and RGB chroma color cycling."""
from __future__ import annotations

import colorsys

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRect, QSize
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget


def rgb_chroma_color(phase: float, saturation: float = 0.85, value: float = 1.0, alpha: int = 255) -> QColor:
    """Returns a smooth rainbow RGB color for the Stealth RGB gaming theme."""
    r, g, b = colorsys.hsv_to_rgb(phase % 1.0, saturation, value)
    return QColor(int(r * 255), int(g * 255), int(b * 255), alpha)


def animate_geometry(widget: QWidget, target: QRect, duration_ms: int = 340, spring: bool = True) -> QPropertyAnimation:
    anim = QPropertyAnimation(widget, b"geometry", widget)
    anim.setDuration(max(60, duration_ms))
    anim.setStartValue(widget.geometry())
    anim.setEndValue(target)
    anim.setEasingCurve(QEasingCurve.Type.OutBack if spring else QEasingCurve.Type.OutCubic)
    if spring:
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        curve = QEasingCurve(QEasingCurve.Type.OutBack)
        curve.setOvershoot(0.75)
        anim.setEasingCurve(curve)
    anim.start()
    return anim


def animate_size(widget: QWidget, target: QSize, duration_ms: int = 320, overshoot: float = 0.65) -> QPropertyAnimation:
    anim = QPropertyAnimation(widget, b"size", widget)
    anim.setDuration(max(60, duration_ms))
    anim.setStartValue(widget.size())
    anim.setEndValue(target)
    curve = QEasingCurve(QEasingCurve.Type.OutBack)
    curve.setOvershoot(overshoot)
    anim.setEasingCurve(curve)
    anim.start()
    return anim


def fade_widget(widget: QWidget, to_opacity: float, duration_ms: int = 220) -> QPropertyAnimation:
    effect = widget.graphicsEffect()
    if not isinstance(effect, QGraphicsOpacityEffect):
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(max(40, duration_ms))
    anim.setStartValue(effect.opacity())
    anim.setEndValue(to_opacity)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.start()
    return anim
