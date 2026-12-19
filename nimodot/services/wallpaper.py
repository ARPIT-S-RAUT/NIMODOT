"""Lively-style MP4 Live Wallpaper engine (strict 50 MB max) supporting BOTH Windows 10 & Windows 11 24H2/25H2 (build 26100+)."""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QVBoxLayout, QWidget

user32 = ctypes.windll.user32
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
user32.SetParent.restype = wintypes.HWND
user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL

GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CHILD = 0x40000000
WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TRANSPARENT = 0x00000020

SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
SWP_FRAMECHANGED = 0x0020
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
HWND_BOTTOM = 1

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


def _embed_behind_desktop_icons(video_hwnd: int) -> tuple[bool, str]:
    """
    Lively Wallpaper-style Progman/WorkerW embedding that works reliably on:
      - Windows 11 24H2 / 25H2 (build 26100+): SHELLDLL_DefView & WorkerW are BOTH children of Progman.
        We reparent to Progman and place video_hwnd directly BELOW SHELLDLL_DefView (above WorkerW!).
      - Windows 10 / 11 22H2-23H2: spawns sibling top-level WorkerW behind SHELLDLL_DefView.
    """
    try:
        progman = user32.FindWindowW("Progman", None)
        if not progman:
            return False, "Progman not found"

        # Tell Progman to prepare WorkerW layer (Lively's standard message)
        res = ctypes.c_size_t(0)
        user32.SendMessageTimeoutW(progman, 0x052C, 0xD, 0x1, 0, 1000, ctypes.byref(res))

        # Check Win11 24H2+/25H2 raised-desktop layout first: SHELLDLL_DefView directly inside Progman
        defview_child = user32.FindWindowExW(progman, 0, "SHELLDLL_DefView", None)
        if defview_child and sys.getwindowsversion().build >= 26000:
            parent = progman
            insert_after = defview_child
            mode = "Win11-24H2-Progman"
        else:
            # Classic Win10 / Win11 22H2-23H2 sibling WorkerW layout
            worker_target = [0]
            WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

            def enum_cb(hwnd, _lp) -> bool:
                dv = user32.FindWindowExW(hwnd, 0, "SHELLDLL_DefView", None)
                if dv:
                    worker_target[0] = user32.FindWindowExW(0, hwnd, "WorkerW", None)
                return True

            user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
            if worker_target[0]:
                parent = worker_target[0]
                insert_after = 0
                mode = "WorkerW"
            else:
                parent = progman
                insert_after = defview_child or HWND_BOTTOM
                mode = "Progman-Fallback"

        # Reparent cleanly as WS_CHILD and strip WS_POPUP so Windows composites video behind icons
        style = user32.GetWindowLongW(video_hwnd, GWL_STYLE) & 0xFFFFFFFF
        style = (style & ~WS_POPUP) | WS_CHILD | WS_VISIBLE
        user32.SetWindowLongW(video_hwnd, GWL_STYLE, ctypes.c_long(style).value)

        ex_style = user32.GetWindowLongW(video_hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
        ex_style |= WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT
        user32.SetWindowLongW(video_hwnd, GWL_EXSTYLE, ctypes.c_long(ex_style).value)

        user32.SetParent(video_hwnd, parent)

        # Size to exact client rect of parent desktop host
        cr = wintypes.RECT()
        user32.GetClientRect(parent, ctypes.byref(cr))
        cw = max(640, cr.right - cr.left)
        ch = max(480, cr.bottom - cr.top)

        user32.SetWindowPos(
            video_hwnd,
            insert_after,
            0,
            0,
            cw,
            ch,
            SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_FRAMECHANGED,
        )
        # Ensure icons remain raised on top
        if defview_child and parent == progman:
            user32.SetWindowPos(defview_child, 0, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        return True, mode
    except Exception as exc:
        return False, str(exc)


class LiveWallpaperWindow(QWidget):
    """Lively-style hardware-accelerated looping .mp4 wallpaper behind desktop icons."""

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowTitle("NIMODOT Live Wallpaper")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet("background: #000000;")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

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
        self._attach_mode = ""
        self._paused_for_fs = False
        self._active = False
        self._last_error = ""
        self.player.errorOccurred.connect(self._on_error)

    def _on_error(self, _err, msg: str) -> None:
        self._last_error = msg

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

        self._last_error = ""
        if path != self._current_path:
            self._current_path = path
            self.player.setSource(QUrl.fromLocalFile(os.path.abspath(path)))

        self._active = True
        self.show()

        # Re-embed right behind desktop icons using Lively-style Win11 24H2+/Win10 placement
        if not self._attached:
            attached, mode = _embed_behind_desktop_icons(int(self.winId()))
            self._attached = attached
            self._attach_mode = mode
        else:
            # Refresh z-order safely
            _embed_behind_desktop_icons(int(self.winId()))

        QTimer.singleShot(120, self.player.play)
        info = f"{msg} · {self._attach_mode}" if self._attach_mode else msg
        return True, info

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
