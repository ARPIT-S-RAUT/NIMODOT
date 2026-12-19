"""TranslucentTB-style native Windows 10/11 taskbar customizer via SetWindowCompositionAttribute."""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QObject, QTimer

from ..core.themes import get_theme
from . import win32

user32 = ctypes.windll.user32

WCA_ACCENT_POLICY = 19
ACCENT_DISABLED = 0
ACCENT_ENABLE_GRADIENT = 1
ACCENT_ENABLE_TRANSPARENTGRADIENT = 2
ACCENT_ENABLE_BLURBEHIND = 3
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4

SW_MAXIMIZE = 3


class ACCENT_POLICY(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint32),  # 0xAABBGGRR
        ("AnimationId", ctypes.c_int),
    ]


class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.UINT),
        ("flags", wintypes.UINT),
        ("showCmd", wintypes.UINT),
        ("ptMinPosition", win32.POINT),
        ("ptMaxPosition", win32.POINT),
        ("rcNormalPosition", win32.RECT),
    ]


def _abgr(r: int, g: int, b: int, a: int) -> int:
    return ((a & 0xFF) << 24) | ((b & 0xFF) << 16) | ((g & 0xFF) << 8) | (r & 0xFF)


def _find_taskbars() -> list[int]:
    hwnds: list[int] = []
    primary = user32.FindWindowW("Shell_TrayWnd", None)
    if primary:
        hwnds.append(int(primary))

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def enum_cb(hwnd, _lp) -> bool:
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value == "Shell_SecondaryTrayWnd":
            hwnds.append(int(hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
    return hwnds


def _is_any_window_maximized() -> bool:
    hwnd = user32.GetForegroundWindow()
    if not hwnd or not user32.IsWindowVisible(hwnd):
        return False
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, cls, 64)
    if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
        return False
    wp = WINDOWPLACEMENT()
    wp.length = ctypes.sizeof(WINDOWPLACEMENT)
    if user32.GetWindowPlacement(hwnd, ctypes.byref(wp)):
        return wp.showCmd == SW_MAXIMIZE
    return False


def _apply_accent(hwnd: int, state: int, color_abgr: int) -> None:
    policy = ACCENT_POLICY()
    policy.AccentState = state
    policy.AccentFlags = 2 if state != ACCENT_DISABLED else 0
    policy.GradientColor = color_abgr
    policy.AnimationId = 0

    data = WINDOWCOMPOSITIONATTRIBDATA()
    data.Attribute = WCA_ACCENT_POLICY
    data.Data = ctypes.cast(ctypes.pointer(policy), ctypes.c_void_p)
    data.SizeOfData = ctypes.sizeof(policy)
    try:
        user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data))
    except Exception:
        pass


class TaskbarStyleService(QObject):
    """Applies Clear / Acrylic / Blur / Opaque / Normal styles to the native Windows taskbar."""

    def __init__(self) -> None:
        super().__init__()
        self._style = "clear"
        self._opacity = 0.55
        self._dynamic_max = True
        self._tint_theme = True
        self._theme_id = "obsidian"

        # Ensure native taskbar is always visible (we enhance it, never replace it)
        win32.restore_native_taskbar()

        self._timer = QTimer(self)
        self._timer.setInterval(450)
        self._timer.timeout.connect(self.apply_now)
        self._timer.start()

    def configure(
        self,
        style: str,
        opacity: float,
        dynamic_maximized: bool,
        tint_from_theme: bool,
        theme_id: str,
    ) -> None:
        self._style = style
        self._opacity = max(0.0, min(1.0, opacity))
        self._dynamic_max = dynamic_maximized
        self._tint_theme = tint_from_theme
        self._theme_id = theme_id
        self.apply_now()

    def apply_now(self) -> None:
        hwnds = _find_taskbars()
        if not hwnds:
            return

        style = self._style
        if self._dynamic_max and style in ("clear", "blur", "acrylic") and _is_any_window_maximized():
            style = "opaque"

        t = get_theme(self._theme_id)
        if self._tint_theme:
            r, g, b = t.base_rgb
        else:
            r, g, b = (8, 9, 12)

        if style == "clear":
            state = ACCENT_ENABLE_TRANSPARENTGRADIENT
            col = _abgr(0, 0, 0, 1)  # Practically invisible transparent glass
        elif style == "blur":
            state = ACCENT_ENABLE_BLURBEHIND
            col = _abgr(r, g, b, max(10, int(self._opacity * 170)))
        elif style == "acrylic":
            state = ACCENT_ENABLE_ACRYLICBLURBEHIND
            # Windows acrylic requires alpha >= 1 to engage properly
            col = _abgr(r, g, b, max(18, int(self._opacity * 200)))
        elif style == "opaque":
            state = ACCENT_ENABLE_GRADIENT
            col = _abgr(r, g, b, 255)
        else:
            state = ACCENT_DISABLED
            col = 0

        for hwnd in hwnds:
            _apply_accent(hwnd, state, col)

    def restore_default(self) -> None:
        win32.restore_native_taskbar()
        for hwnd in _find_taskbars():
            _apply_accent(hwnd, ACCENT_DISABLED, 0)

    def stop(self) -> None:
        self._timer.stop()
        self.restore_default()
