"""Live desktop window enumeration, focus/minimize/close, and HICON -> QPixmap conversion."""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass

from PySide6.QtGui import QImage, QPixmap

from . import win32

WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)


@dataclass
class RunningWindow:
    hwnd: int
    pid: int
    title: str
    is_active: bool
    is_minimized: bool
    icon: QPixmap | None = None


class TaskbarService:
    def __init__(self) -> None:
        self._own_pid = os.getpid()
        self._hidden_by_us = False

    def set_native_hidden(self, hide: bool) -> None:
        win32.set_native_taskbar_hidden(hide)
        self._hidden_by_us = hide

    def restore_native(self) -> None:
        win32.restore_native_taskbar()
        self._hidden_by_us = False

    def get_running_windows(self, max_count: int = 9) -> list[RunningWindow]:
        results: list[RunningWindow] = []
        active_hwnd = win32.user32.GetForegroundWindow()

        def callback(hwnd: int, _lparam: int) -> bool:
            if len(results) >= max_count:
                return False
            if not win32.user32.IsWindowVisible(hwnd):
                return True
            ex_style = win32.user32.GetWindowLongW(hwnd, win32.GWL_EXSTYLE)
            if ex_style & win32.WS_EX_TOOLWINDOW:
                return True

            cloaked = ctypes.c_int(0)
            try:
                if win32.dwmapi.DwmGetWindowAttribute(hwnd, win32.DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0:
                    if cloaked.value != 0:
                        return True
            except Exception:
                pass

            length = win32.user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True

            pid = wintypes.DWORD()
            win32.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == self._own_pid:
                return True

            buf = ctypes.create_unicode_buffer(length + 1)
            win32.user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
            if not title or title in ("Program Manager", "Windows Input Experience"):
                return True

            results.append(
                RunningWindow(
                    hwnd=int(hwnd),
                    pid=int(pid.value),
                    title=title,
                    is_active=int(hwnd) == int(active_hwnd),
                    is_minimized=bool(win32.user32.IsIconic(hwnd)),
                    icon=self._get_icon_pixmap(int(hwnd)),
                )
            )
            return True

        win32.user32.EnumWindows(WNDENUMPROC(callback), 0)
        return results

    @staticmethod
    def _get_icon_pixmap(hwnd: int) -> QPixmap | None:
        try:
            hicon = ctypes.c_void_p(0)
            res = ctypes.c_size_t(0)
            win32.user32.SendMessageTimeoutW(
                hwnd, win32.WM_GETICON, win32.ICON_BIG, 0, 2, 80, ctypes.byref(res)
            )
            hicon = res.value
            if not hicon:
                win32.user32.SendMessageTimeoutW(
                    hwnd, win32.WM_GETICON, win32.ICON_SMALL2, 0, 2, 80, ctypes.byref(res)
                )
                hicon = res.value
            if not hicon:
                return None

            # Use Qt's native Windows HICON helper if available
            if hasattr(QImage, "fromHICON"):
                img = QImage.fromHICON(int(hicon))
                if not img.isNull():
                    return QPixmap.fromImage(img)
        except Exception:
            pass
        return None

    @staticmethod
    def activate_or_toggle(hwnd: int) -> None:
        if not hwnd:
            return
        try:
            fg = win32.user32.GetForegroundWindow()
            if win32.user32.IsIconic(hwnd):
                win32.user32.ShowWindow(hwnd, win32.SW_RESTORE)
                win32.user32.SetForegroundWindow(hwnd)
            elif int(fg) == int(hwnd):
                win32.user32.ShowWindow(hwnd, win32.SW_MINIMIZE)
            else:
                win32.user32.SetForegroundWindow(hwnd)
        except Exception:
            pass

    @staticmethod
    def close_window(hwnd: int) -> None:
        if hwnd:
            win32.user32.PostMessageW(hwnd, win32.WM_CLOSE, 0, 0)

    def shutdown(self) -> None:
        if self._hidden_by_us:
            self.restore_native()
