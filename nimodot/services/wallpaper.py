"""Lively-style Live Wallpaper engine (50 MB max) using QVideoSink + QPainter on Win11 24H2+/Win10.

Why QVideoSink + QPainter instead of QVideoWidget?
- QVideoWidget creates an internal DXGI/Media Foundation child swapchain that loses its surface
  and renders blank/black when reparented into Progman/WorkerW on Windows 11 24H2/25H2 (build 26100+).
- QVideoSink decodes frames cleanly (via Qt's bundled FFmpeg backend, supporting .mp4, .webm, .mkv, .mov)
  and paints them straight onto a WS_EX_LAYERED Progman child window (SetLayeredWindowAttributes alpha=255)
  placed directly between SHELLDLL_DefView (desktop icons) and WorkerW (static wallpaper).
"""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame, QVideoSink
from PySide6.QtWidgets import QWidget

user32 = ctypes.windll.user32
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
user32.SetParent.restype = wintypes.HWND
user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD]
user32.SetLayeredWindowAttributes.restype = wintypes.BOOL
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClientRect.restype = wintypes.BOOL
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowExW.restype = wintypes.HWND

GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CHILD = 0x40000000
WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
WS_CLIPSIBLINGS = 0x04000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000

LWA_ALPHA = 0x00000002

SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
SWP_FRAMECHANGED = 0x0020
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
HWND_TOP = 0
HWND_BOTTOM = 1

MAX_WALLPAPER_BYTES = 50 * 1024 * 1024  # 50 MB hard cap for RAM-friendly playback
SUPPORTED_EXTS = (".mp4", ".webm", ".mkv", ".mov")
SPI_SETDESKWALLPAPER = 20
SPIF_UPDATEINIFILE = 0x01
SPIF_SENDWININICHANGE = 0x02


def apply_static_wallpaper(path: str) -> tuple[bool, str]:
    """Sets the real Windows desktop wallpaper in 1 click."""
    p = Path(path)
    if not p.exists() or not p.is_file():
        return False, "Wallpaper image not found."
    try:
        user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, wintypes.LPCWSTR, wintypes.UINT]
        user32.SystemParametersInfoW.restype = wintypes.BOOL
        ok = bool(
            user32.SystemParametersInfoW(
                SPI_SETDESKWALLPAPER,
                0,
                str(p.resolve()),
                SPIF_UPDATEINIFILE | SPIF_SENDWININICHANGE,
            )
        )
        return (True, f"Wallpaper applied: {p.name}") if ok else (False, "Windows rejected wallpaper change.")
    except Exception as exc:
        return False, str(exc)


def validate_mp4_wallpaper(path: str) -> tuple[bool, str]:
    if not path:
        return False, "No file selected."
    p = Path(path)
    if not p.exists() or not p.is_file():
        return False, "File does not exist."
    if p.suffix.lower() not in SUPPORTED_EXTS:
        return False, "Supported formats: .mp4, .webm, .mkv, .mov"
    size = p.stat().st_size
    if size == 0:
        return False, "File is empty."
    if size > MAX_WALLPAPER_BYTES:
        mb = size / (1024 * 1024)
        return False, f"File is {mb:.1f} MB — maximum allowed is 50 MB."
    return True, f"Ready ({size / (1024 * 1024):.1f} MB)"


def _embed_behind_desktop_icons(video_hwnd: int) -> tuple[bool, str, tuple[int, int]]:
    """
    Lively Wallpaper-style Progman/WorkerW embedding:
      - Windows 11 24H2 / 25H2 (build 26100+): SHELLDLL_DefView & WorkerW are BOTH children of
        Progman (which uses WS_EX_NOREDIRECTIONBITMAP). We attach our window as a WS_EX_LAYERED
        (alpha=255) WS_CHILD directly BELOW SHELLDLL_DefView and ABOVE WorkerW.
      - Windows 10 / 11 22H2-23H2: spawns a sibling top-level WorkerW behind SHELLDLL_DefView.
    """
    try:
        progman = user32.FindWindowW("Progman", None)
        if not progman:
            return False, "Progman not found", (0, 0)

        # Ask Progman to ensure WorkerW desktop layer is initialized
        res = ctypes.c_size_t(0)
        user32.SendMessageTimeoutW(progman, 0x052C, 0xD, 0x1, 0, 1000, ctypes.byref(res))

        defview_child = user32.FindWindowExW(progman, 0, "SHELLDLL_DefView", None)
        worker_child = user32.FindWindowExW(progman, 0, "WorkerW", None)
        build = sys.getwindowsversion().build

        if defview_child and build >= 26000:
            parent = progman
            insert_after = defview_child
            mode = f"Win11-Progman ({build})"
        else:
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
                insert_after = HWND_TOP
                mode = "WorkerW"
            else:
                parent = progman
                insert_after = defview_child or HWND_BOTTOM
                mode = "Progman-Fallback"

        # Strip WS_POPUP, mark as WS_CHILD | WS_VISIBLE | WS_CLIPSIBLINGS
        style = user32.GetWindowLongW(video_hwnd, GWL_STYLE) & 0xFFFFFFFF
        style = (style & ~WS_POPUP) | WS_CHILD | WS_VISIBLE | WS_CLIPSIBLINGS
        user32.SetWindowLongW(video_hwnd, GWL_STYLE, ctypes.c_long(style).value)

        # Mark as WS_EX_LAYERED + click-through/non-activating (required for Win11 24H2+ raised desktop)
        ex_style = user32.GetWindowLongW(video_hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
        ex_style |= WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT
        user32.SetWindowLongW(video_hwnd, GWL_EXSTYLE, ctypes.c_long(ex_style).value)

        user32.SetParent(video_hwnd, parent)
        user32.SetLayeredWindowAttributes(video_hwnd, 0, 255, LWA_ALPHA)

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

        # Keep icons on top and static WorkerW beneath our video canvas
        if parent == progman:
            if worker_child and worker_child != video_hwnd:
                user32.SetWindowPos(worker_child, video_hwnd, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
            if defview_child:
                user32.SetWindowPos(defview_child, HWND_TOP, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)

        return True, mode, (cw, ch)
    except Exception as exc:
        return False, str(exc), (0, 0)


class LiveWallpaperWindow(QWidget):
    """Lively-style looping video wallpaper behind desktop icons via QVideoSink + QPainter."""

    status_changed = Signal(bool, str)  # (ok, status_text)

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowTitle("NIMODOT Live Wallpaper")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._frame: QImage | None = None
        self._frame_count = 0
        self._video_size = (0, 0)
        self._current_path = ""
        self._attached = False
        self._attach_mode = ""
        self._paused_for_fs = False
        self._active = False
        self._last_error = ""
        self._last_status = "Live wallpaper off"

        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self._on_frame)

        self.audio = QAudioOutput(self)
        self.audio.setMuted(True)
        self.audio.setVolume(0.0)

        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoSink(self.sink)
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self.player.errorOccurred.connect(self._on_error)
        self.player.mediaStatusChanged.connect(self._on_media_status)
        self.player.playbackStateChanged.connect(self._on_playback_state)

        self._watchdog = QTimer(self)
        self._watchdog.setSingleShot(True)
        self._watchdog.setInterval(3000)
        self._watchdog.timeout.connect(self._check_first_frame)

    def _emit_status(self, ok: bool, msg: str) -> None:
        self._last_status = msg
        self.status_changed.emit(ok, msg)

    def _on_frame(self, frame: QVideoFrame) -> None:
        if not self._active or not frame.isValid():
            return
        img = frame.toImage()
        if img.isNull():
            return
        self._frame = img
        self._frame_count += 1
        self._video_size = (img.width(), img.height())
        if self._frame_count == 1:
            mode = f" · {self._attach_mode}" if self._attach_mode else ""
            self._emit_status(True, f"Playing {img.width()}×{img.height()}{mode}")
        self.update()

    def _on_error(self, _err, msg: str) -> None:
        self._last_error = msg or "Decoder error"
        self._emit_status(False, f"Playback error: {self._last_error}")

    def _on_media_status(self, status) -> None:
        if not self._active:
            return
        if status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._emit_status(False, "Invalid or unsupported video codec.")
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.player.setPosition(0)
            self.player.play()

    def _on_playback_state(self, state) -> None:
        if not self._active or self._paused_for_fs:
            return
        if state == QMediaPlayer.PlaybackState.PlayingState and self._frame_count == 0:
            self._emit_status(True, f"Starting video… ({self._attach_mode})")

    def _check_first_frame(self) -> None:
        if self._active and not self._paused_for_fs and self._frame_count == 0 and not self._last_error:
            self._emit_status(False, "No video frames decoded — try H.264 .mp4")

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(self.rect())
        if self._frame is not None and not self._frame.isNull():
            # Cover-fit (KeepAspectRatioByExpanding) centered crop
            fw = float(self._frame.width())
            fh = float(self._frame.height())
            rw = rect.width()
            rh = rect.height()
            if fw > 0 and fh > 0 and rw > 0 and rh > 0:
                src_aspect = fw / fh
                dst_aspect = rw / rh
                if src_aspect > dst_aspect:
                    crop_w = fh * dst_aspect
                    src = QRectF((fw - crop_w) * 0.5, 0.0, crop_w, fh)
                else:
                    crop_h = fw / dst_aspect
                    src = QRectF(0.0, (fh - crop_h) * 0.5, fw, crop_h)
                p.drawImage(rect, self._frame, src)
                return
        p.fillRect(rect, QColor(0, 0, 0))

    def configure(self, enabled: bool, path: str, muted: bool = True) -> tuple[bool, str]:
        self.audio.setMuted(muted)
        self.audio.setVolume(0.0 if muted else 0.35)

        if not enabled or not path:
            self.stop_wallpaper()
            self._emit_status(True, "Live wallpaper off")
            return True, "Live wallpaper off"

        ok, msg = validate_mp4_wallpaper(path)
        if not ok:
            self.stop_wallpaper()
            self._emit_status(False, msg)
            return False, msg

        self._last_error = ""
        abs_path = os.path.abspath(path)
        path_changed = abs_path != self._current_path
        if path_changed:
            self._current_path = abs_path
            self._frame_count = 0
            self._frame = None

        self._active = True
        self.show()

        # Attach & size BEFORE starting media playback so geometry & Win11 24H2+ layering are ready
        attached, mode, _sz = _embed_behind_desktop_icons(int(self.winId()))
        self._attached = attached
        self._attach_mode = mode

        if not attached:
            self._emit_status(False, f"Desktop attach failed: {mode}")
            return False, f"Desktop attach failed: {mode}"

        if path_changed or self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            if path_changed:
                self.player.setSource(QUrl.fromLocalFile(abs_path))
            self._frame_count = 0
            self._watchdog.start()
            QTimer.singleShot(80, self.player.play)
            status = f"Loading… {msg} · {mode}"
            self._emit_status(True, status)
            return True, status

        res_txt = f"{self._video_size[0]}×{self._video_size[1]}" if self._video_size[0] else msg
        status = f"Playing {res_txt} · {mode}"
        self._emit_status(True, status)
        return True, status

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
        self._watchdog.stop()
        self.player.stop()
        self._frame = None
        self._frame_count = 0
        self.hide()
