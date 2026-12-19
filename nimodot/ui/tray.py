"""Custom-drawn vector system tray icon and quick menu for NIMODOT."""
from __future__ import annotations

import webbrowser

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def create_nimodot_tray_icon() -> QIcon:
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    glow = QRadialGradient(QPointF(32, 32), 30)
    glow.setColorAt(0.0, QColor(0, 245, 255, 190))
    glow.setColorAt(1.0, QColor(0, 245, 255, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawEllipse(2, 2, 60, 60)

    body = QRectF(10, 14, 44, 36)
    grad = QLinearGradient(body.topLeft(), body.bottomRight())
    grad.setColorAt(0.0, QColor("#334155"))
    grad.setColorAt(1.0, QColor("#090D16"))
    p.setBrush(grad)
    p.setPen(QPen(QColor("#00F5FF"), 2.4))
    p.drawRoundedRect(body, 14, 14)

    # Bright visor eyes
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#7DD3FC"))
    p.drawRoundedRect(20, 26, 8, 12, 4, 4)
    p.drawRoundedRect(36, 26, 8, 12, 4, 4)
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
