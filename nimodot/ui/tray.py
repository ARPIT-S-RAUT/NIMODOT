"""Custom-drawn vector system tray icon matching the plump peeking Nimo mascot."""
from __future__ import annotations

import webbrowser

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def create_nimodot_tray_icon() -> QIcon:
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.translate(30, 36)

    ink = QColor("#08090C")
    # Ears
    p.setPen(QPen(ink, 2.0))
    p.setBrush(QColor("#F3F4F6"))
    p.drawEllipse(QRectF(-25, -7, 11, 16))
    p.drawEllipse(QRectF(14, -7, 11, 16))

    # Head
    head = QRectF(-21, -18, 42, 35)
    g = QLinearGradient(head.left(), head.top(), head.left(), head.bottom())
    g.setColorAt(0.0, QColor("#FFFFFF"))
    g.setColorAt(1.0, QColor("#D5DAE2"))
    p.setBrush(g)
    p.drawEllipse(head)

    # Black visor
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#050608"))
    p.drawRoundedRect(QRectF(-15.5, -10.5, 31, 21), 9.5, 9.5)

    # Happy ^ ^ white arcs
    p.setPen(QPen(QColor("#FFFFFF"), 3.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for cx in (-7.2, 7.2):
        arc = QPainterPath()
        arc.moveTo(cx - 4.2, 2.0)
        arc.quadTo(cx, -4.4, cx + 4.2, 2.0)
        p.drawPath(arc)

    # Two little peeking paws
    p.setPen(QPen(ink, 2.0))
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QRectF(-18, 10, 14, 9.5))
    p.drawEllipse(QRectF(4, 10, 14, 9.5))

    # Upper-right white reaction ticks
    p.setPen(QPen(QColor("#FFFFFF"), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(17, -18), QPointF(19.5, -26))
    p.drawLine(QPointF(21.5, -15), QPointF(28.5, -19.5))

    p.end()
    return QIcon(pm)


class NimodotTray(QSystemTrayIcon):
    open_settings = Signal()
    toggle_island = Signal()
    toggle_fps_hud = Signal()
    toggle_widgets = Signal()
    toggle_dock = Signal()
    toggle_sleep = Signal()
    restore_taskbar = Signal()
    exit_app = Signal()

    def __init__(self, api_docs_url: str, parent=None) -> None:
        super().__init__(create_nimodot_tray_icon(), parent)
        self.setToolTip("NIMODOT — Liquid Glass Companion")
        menu = QMenu()

        for text, sig in (
            ("Open NIMODOT Hub", self.open_settings),
            ("Toggle Dynamic Island", self.toggle_island),
            ("Toggle Gaming FPS HUD", self.toggle_fps_hud),
            ("Toggle Desktop Widgets", self.toggle_widgets),
            ("Toggle Custom Dock", self.toggle_dock),
            ("Sleep / Wake Nimo", self.toggle_sleep),
        ):
            act = QAction(text, menu)
            act.triggered.connect(sig.emit)
            menu.addAction(act)

        menu.addSeparator()
        act_api = QAction("Open Local API Docs (/docs)", menu)
        act_api.triggered.connect(lambda: webbrowser.open(api_docs_url))
        menu.addAction(act_api)

        act_tb = QAction("Restore Windows Taskbar", menu)
        act_tb.triggered.connect(self.restore_taskbar.emit)
        menu.addAction(act_tb)

        menu.addSeparator()
        act_exit = QAction("Exit NIMODOT", menu)
        act_exit.triggered.connect(self.exit_app.emit)
        menu.addAction(act_exit)

        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.DoubleClick, QSystemTrayIcon.ActivationReason.Trigger):
            self.open_settings.emit()
