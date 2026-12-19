"""RAM-friendly MP4 Live Wallpaper engine (strict 50 MB max) embedded behind desktop icons via WorkerW."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import win32

MAX_WALLPAPER_BYTES = 50 * 1024 * 1024  # 50 MB hard cap for RAM-friendly playback


def validate_mp4_wallpaper(path: str) -> tuple[bool, str]:
    if not path:
        return False, "No file selected."
    p = Path(path)
    if not p.exists() or not p.is_file():
        return False, "File does not exist."
    if p.suffix.lower() != ".mp4":
        return False, "Only .mp4 video files are supported."
    size = p.stat().st_size
    if size > MAX_WALLPAPER_BYTES:
        mb = size / (1024 * 1024)
        return False, f"File is {mb:.1f} MB — maximum allowed is 50 MB."
    return True, f"Ready ({size / (1024 * 1024):.1f} MB)"


class LiveWallpaperWindow(QWidget):
    """Plays a looping .mp4 video strictly behind desktop icons (WorkerW layer)."""

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowTitle("NIMODOT Live Wallpaper")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnBottomHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)

        self.video = QVideoWidget(self)
        self.video.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        lay.addWidget(self.video)

        self.audio = QAudioOutput(self)
        self.audio.setMuted(True)
        self.audio.setVolume(0.0)

        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.setLoops(QMediaPlayer.Loops.Infinite)

        self._current_path = ""
        self._attached = False
        self._paused_for_fs = False
        self._active = False

    def configure(self, enabled: bool, path: str, muted: bool = True) -> tuple[bool, str]:
        self.audio.setMuted(muted)
        self.audio.setVolume(0.0 if muted else 0.35)

        if not enabled or not path:
            self.stop_wallpaper()
            return True, "Live wallpaper off"

        ok, msg = validate_mp4_wallpaper(path)
        if not ok:
            self.stop_wallpaper()
            return False, msg

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())

        if path != self._current_path:
            self._current_path = path
            self.player.setSource(QUrl.fromLocalFile(os.path.abspath(path)))

        self._active = True
        self.show()
        if not self._attached:
            self._attached = win32.attach_to_worker_w(int(self.winId()))
        self.player.play()
        return True, msg

    def set_fullscreen_pause(self, fullscreen: bool, auto_pause: bool) -> None:
        if not self._active or not auto_pause:
            return
        if fullscreen and not self._paused_for_fs:
            self._paused_for_fs = True
            self.player.pause()
        elif not fullscreen and self._paused_for_fs:
            self._paused_for_fs = False
            self.player.play()

    def stop_wallpaper(self) -> None:
        self._active = False
        self._paused_for_fs = False
        self.player.stop()
        self.hide()
