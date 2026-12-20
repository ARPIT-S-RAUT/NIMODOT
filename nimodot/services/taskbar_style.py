"""TranslucentTB-style native Windows 10/11 taskbar customizer.

How it works:
- Windows 11 (build 22000+): The taskbar is rendered by XAML Islands (Taskbar.TaskbarFrame ->
  BackgroundFill / BackgroundStroke) on top of Shell_TrayWnd. We inject our tiny native COM DLL
  (NimodotTaskbarTAP.dll) into explorer.exe using Windows' built-in InitializeXamlDiagnosticsEx
  API, stream style/color changes over Local\\NIMODOT_TASKBAR_STATE shared memory, AND pair it
  with SetWindowCompositionAttribute so real Clear / Blur / Acrylic / Opaque shine right through.
- Windows 10: Falls back cleanly to SetWindowCompositionAttribute (WCA_ACCENT_POLICY).
"""
from __future__ import annotations

import ctypes
import os
import shutil
import struct
import sys
import threading
import uuid
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from ..core.themes import get_theme
from . import win32

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

WCA_ACCENT_POLICY = 19
ACCENT_DISABLED = 0
ACCENT_ENABLE_GRADIENT = 1
ACCENT_ENABLE_TRANSPARENTGRADIENT = 2
ACCENT_ENABLE_BLURBEHIND = 3
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4

SW_MAXIMIZE = 3

PAGE_READWRITE = 0x04
FILE_MAP_ALL_ACCESS = 0xF001F
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

SHMEM_NAME = "Local\\NIMODOT_TASKBAR_STATE"
STATE_MAGIC = 0x4E494D4F  # 'NIMO'
STATE_VERSION = 1
# uint32 magic, version, seq, mode, uint8 r,g,b,a, uint32 flags, uint32[2] reserved -> 32 bytes
STATE_FMT = "<IIIIBBBBIII"
STATE_SIZE = struct.calcsize(STATE_FMT)

MODE_MAP = {
    "normal": 0,
    "clear": 1,
    "blur": 2,
    "acrylic": 3,
    "opaque": 4,
}

# {8E7F6B41-3C2A-4D9E-B18F-7A5C2E9D4011}
TAP_CLSID_STR = "{8E7F6B41-3C2A-4D9E-B18F-7A5C2E9D4011}"


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _make_guid(guid_str: str) -> GUID:
    u = uuid.UUID(guid_str)
    g = GUID()
    b = u.bytes_le
    ctypes.memmove(ctypes.byref(g), b, 16)
    return g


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


kernel32.CreateFileMappingW.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.LPCWSTR,
]
kernel32.CreateFileMappingW.restype = ctypes.c_void_p
kernel32.MapViewOfFile.argtypes = [
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_size_t,
]
kernel32.MapViewOfFile.restype = ctypes.c_void_p
kernel32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
kernel32.UnmapViewOfFile.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD


def _abgr(r: int, g: int, b: int, a: int) -> int:
    return ((a & 0xFF) << 24) | ((b & 0xFF) << 16) | ((g & 0xFF) << 8) | (r & 0xFF)


def _find_taskbars(include_tray_overflow: bool = False) -> list[int]:
    hwnds: list[int] = []
    primary = user32.FindWindowW("Shell_TrayWnd", None)
    if primary:
        hwnds.append(int(primary))

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def enum_cb(hwnd, _lp) -> bool:
        cls = ctypes.create_unicode_buffer(96)
        user32.GetClassNameW(hwnd, cls, 96)
        if cls.value == "Shell_SecondaryTrayWnd":
            hwnds.append(int(hwnd))
        elif include_tray_overflow and cls.value == "TopLevelWindowForOverflowXamlIsland":
            hwnds.append(int(hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
    return hwnds


def _find_process_pid_by_name(exe_name: str) -> int:
    try:
        import psutil
        target = exe_name.lower()
        for p in psutil.process_iter(["pid", "name"]):
            if (p.info.get("name") or "").lower() == target:
                return int(p.info["pid"])
    except Exception:
        pass
    return 0


def _get_explorer_pid() -> int:
    tray = user32.FindWindowW("Shell_TrayWnd", None)
    if not tray:
        return 0
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(tray, ctypes.byref(pid))
    return int(pid.value)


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


def _find_bundled_tap_dll() -> Path | None:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS) / "NimodotTaskbarTAP.dll")
    here = Path(__file__).resolve()
    candidates.append(here.parent.parent.parent / "native" / "NimodotTaskbarTAP" / "NimodotTaskbarTAP.dll")
    candidates.append(Path(os.getcwd()) / "NimodotTaskbarTAP.dll")
    for c in candidates:
        if c.exists() and c.is_file():
            return c
    return None


def _stage_tap_dll() -> Path | None:
    """Copy TAP DLL with a content-hash filename so locked older DLLs never block upgrades."""
    import hashlib

    src = _find_bundled_tap_dll()
    if src is None:
        return None
    appdata = Path(os.environ.get("APPDATA", str(Path.home()))) / "NIMODOT"
    appdata.mkdir(parents=True, exist_ok=True)
    try:
        digest = hashlib.sha256(src.read_bytes()).hexdigest()[:8]
        dst = appdata / f"NimodotTaskbarTAP_{digest}.dll"
        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
            shutil.copy2(src, dst)
        return dst
    except PermissionError:
        return dst if "dst" in locals() and dst.exists() else src
    except Exception:
        return src


def _inject_xaml_tap(explorer_pid: int, dll_path: Path) -> tuple[bool, str]:
    """Call Windows.UI.Xaml.dll!InitializeXamlDiagnosticsEx to load NimodotTaskbarTAP.dll."""
    try:
        xaml = ctypes.WinDLL(r"C:\Windows\System32\Windows.UI.Xaml.dll")
    except Exception as exc:
        return False, f"Windows.UI.Xaml.dll unavailable ({exc})"

    try:
        init_fn = xaml.InitializeXamlDiagnosticsEx
    except AttributeError:
        return False, "InitializeXamlDiagnosticsEx not exported"

    init_fn.argtypes = [
        wintypes.LPCWSTR,  # endPointName
        wintypes.DWORD,    # pid
        wintypes.LPCWSTR,  # wszDllXamlDiagnostics
        wintypes.LPCWSTR,  # wszTAPDllName
        GUID,              # tapClsid
        wintypes.LPCWSTR,  # wszInitializationData
    ]
    init_fn.restype = ctypes.c_long  # HRESULT

    clsid = _make_guid(TAP_CLSID_STR)
    dll_str = str(dll_path.resolve())
    last_hr = 0
    for idx in range(1, 9):
        ep = f"VisualDiagConnection{idx}"
        hr = int(init_fn(ep, explorer_pid, None, dll_str, clsid, ""))
        last_hr = hr
        if hr >= 0:
            return True, f"XAML TAP active ({ep})"
    return False, f"TAP init returned 0x{last_hr & 0xFFFFFFFF:08X}"


class TaskbarStyleService(QObject):
    """Applies Clear / Acrylic / Blur / Opaque / Normal styles to the native Windows 10/11 taskbar."""

    tap_status_changed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._style = "clear"
        self._opacity = 0.55
        self._dynamic_max = True
        self._tint_theme = True
        self._match_media_color = True
        self._style_start_menu = True
        self._style_control_center = True
        self._style_tray_overflow = True
        self._media_cover_rgb: tuple[int, int, int] | None = None
        self._theme_id = "obsidian"
        self._seq = 0
        self._injected_pids: dict[str, int] = {}
        self._injecting: set[str] = set()
        self._retry_after: dict[str, float] = {}
        self._tap_status = "Initializing…"
        self._is_win11 = sys.getwindowsversion().build >= 22000

        self._hmap = kernel32.CreateFileMappingW(
            INVALID_HANDLE_VALUE, None, PAGE_READWRITE, 0, STATE_SIZE, SHMEM_NAME
        )
        self._view = (
            kernel32.MapViewOfFile(self._hmap, FILE_MAP_ALL_ACCESS, 0, 0, STATE_SIZE)
            if self._hmap
            else None
        )

        # Ensure native taskbar is always visible (we enhance it, never replace it)
        win32.restore_native_taskbar()

        self._timer = QTimer(self)
        self._timer.setInterval(450)
        self._timer.timeout.connect(self.apply_now)
        self._timer.start()

    @property
    def tap_status(self) -> str:
        return self._tap_status

    def _set_tap_status(self, msg: str) -> None:
        if msg != self._tap_status:
            self._tap_status = msg
            self.tap_status_changed.emit(msg)

    def _write_shared_state(self, mode: int, r: int, g: int, b: int, a: int, flags: int) -> None:
        if not self._view:
            return
        self._seq = (self._seq + 1) & 0xFFFFFFFF
        payload = struct.pack(
            STATE_FMT,
            STATE_MAGIC,
            STATE_VERSION,
            self._seq,
            mode,
            r & 0xFF,
            g & 0xFF,
            b & 0xFF,
            a & 0xFF,
            flags,
            0,
            0,
        )
        ctypes.memmove(self._view, payload, len(payload))

    def _ensure_tap_injected(self) -> None:
        if not self._is_win11:
            self._set_tap_status("Active (Windows 10 Accent)")
            return
        dll = _stage_tap_dll()
        if dll is None:
            self._set_tap_status("Accent-only (NimodotTaskbarTAP.dll not bundled)")
            return

        targets: list[tuple[str, int]] = []
        exp_pid = _get_explorer_pid()
        if exp_pid:
            targets.append(("explorer", exp_pid))
        if self._style_start_menu:
            sp = _find_process_pid_by_name("StartMenuExperienceHost.exe")
            if sp:
                targets.append(("start", sp))
        if self._style_control_center:
            cp = _find_process_pid_by_name("ShellExperienceHost.exe")
            if cp:
                targets.append(("control", cp))

        import time as _time

        now = _time.monotonic()
        for label, pid in targets:
            if self._injected_pids.get(label) == pid or label in self._injecting:
                continue
            if now < self._retry_after.get(label, 0.0):
                continue
            self._injecting.add(label)

            def _worker(lbl: str = label, target_pid: int = pid) -> None:
                try:
                    ok, msg = _inject_xaml_tap(target_pid, dll)
                    if ok:
                        self._injected_pids[lbl] = target_pid
                    else:
                        # Retry gracefully (e.g. ShellExperienceHost XAML not opened yet)
                        self._retry_after[lbl] = _time.monotonic() + 8.0
                    if lbl == "explorer":
                        active_cnt = len(self._injected_pids)
                        suffix = f" ({active_cnt} shell hosts)" if active_cnt > 1 else ""
                        self._set_tap_status(f"{msg}{suffix}")
                except Exception as exc:
                    self._retry_after[lbl] = _time.monotonic() + 10.0
                    if lbl == "explorer":
                        self._set_tap_status(f"TAP error: {exc}")
                finally:
                    self._injecting.discard(lbl)

            threading.Thread(target=_worker, daemon=True, name=f"nimodot-tap-{label}").start()

    def configure(
        self,
        style: str,
        opacity: float,
        dynamic_maximized: bool,
        tint_from_theme: bool,
        theme_id: str,
        match_media_color: bool = True,
        style_start_menu: bool = True,
        style_control_center: bool = True,
        style_tray_overflow: bool = True,
    ) -> None:
        self._style = style
        self._opacity = max(0.0, min(1.0, opacity))
        self._dynamic_max = dynamic_maximized
        self._tint_theme = tint_from_theme
        self._match_media_color = match_media_color
        self._style_start_menu = style_start_menu
        self._style_control_center = style_control_center
        self._style_tray_overflow = style_tray_overflow
        self._theme_id = theme_id
        self.apply_now()

    def set_media_color(self, hex_color: str, is_playing: bool) -> None:
        rgb: tuple[int, int, int] | None = None
        if is_playing and hex_color and hex_color.startswith("#") and len(hex_color) == 7:
            try:
                rgb = (
                    int(hex_color[1:3], 16),
                    int(hex_color[3:5], 16),
                    int(hex_color[5:7], 16),
                )
            except ValueError:
                rgb = None
        if rgb != self._media_cover_rgb:
            self._media_cover_rgb = rgb
            self.apply_now()

    def apply_now(self) -> None:
        self._ensure_tap_injected()

        hwnds = _find_taskbars(include_tray_overflow=self._style_tray_overflow)
        if not hwnds:
            return

        style = self._style
        if self._dynamic_max and style in ("clear", "blur", "acrylic") and _is_any_window_maximized():
            style = "opaque"

        t = get_theme(self._theme_id)
        use_media = self._match_media_color and self._media_cover_rgb is not None
        if use_media and self._media_cover_rgb is not None:
            mr, mg, mb = self._media_cover_rgb
            br, bg, bb = t.base_rgb
            # Keep taskbar slightly deepened so icons & tray labels stay crisp
            r = int(mr * 0.72 + br * 0.28)
            g = int(mg * 0.72 + bg * 0.28)
            b = int(mb * 0.72 + bb * 0.28)
        elif self._tint_theme:
            r, g, b = t.base_rgb
        else:
            r, g, b = (12, 13, 18)

        mode = MODE_MAP.get(style, 0)
        if style == "clear":
            if use_media:
                # Subtle ambient cover-color wash over transparent taskbar while playing
                state = ACCENT_ENABLE_TRANSPARENTGRADIENT
                alpha = max(36, min(92, int(self._opacity * 95)))
                col = _abgr(r, g, b, alpha)
            else:
                state = ACCENT_ENABLE_TRANSPARENTGRADIENT
                alpha = 1
                col = _abgr(0, 0, 0, 1)
        elif style == "blur":
            # Windows 11 24H2/25H2 renders legacy ACCENT_ENABLE_BLURBEHIND as solid black!
            # Use low-alpha Acrylic on Win11 for real smooth frosted blur.
            state = ACCENT_ENABLE_ACRYLICBLURBEHIND if self._is_win11 else ACCENT_ENABLE_BLURBEHIND
            alpha = max(14, min(95, int(self._opacity * 95)))
            col = _abgr(r, g, b, alpha)
        elif style == "acrylic":
            state = ACCENT_ENABLE_ACRYLICBLURBEHIND
            alpha = max(32 if use_media else 22, int(self._opacity * 190))
            col = _abgr(r, g, b, alpha)
        elif style == "opaque":
            state = ACCENT_ENABLE_GRADIENT
            # Avoid pitch-black blackout when theme base is near #000
            if (r + g + b) < 50:
                r, g, b = max(r, 28), max(g, 31), max(b, 42)
            alpha = 255
            col = _abgr(r, g, b, 255)
        else:
            # Normal: restore XAML original brush/opacity & leave Win32 accent off
            state = ACCENT_DISABLED
            alpha = 0
            col = 0

        # Broadcast to Explorer + Start Menu + Control Center + Tray Overflow XAML TAP (Win11)
        if style == "normal":
            flags = 2
        else:
            flags = 1 | 4  # active + taskbar
            if self._style_start_menu:
                flags |= 8
            if self._style_control_center:
                flags |= 16
            if self._style_tray_overflow:
                flags |= 32
        self._write_shared_state(mode, r, g, b, alpha, flags)

        # Also apply Win32 backdrop policy so Blur / Acrylic / Clear show cleanly behind XAML
        for hwnd in hwnds:
            _apply_accent(hwnd, state, col)

    def restore_default(self) -> None:
        self._write_shared_state(0, 0, 0, 0, 0, 2)
        win32.restore_native_taskbar()
        for hwnd in _find_taskbars(include_tray_overflow=True):
            _apply_accent(hwnd, ACCENT_DISABLED, 0)

    def stop(self) -> None:
        self._timer.stop()
        self.restore_default()
        if self._view:
            kernel32.UnmapViewOfFile(self._view)
            self._view = None
        if self._hmap:
            kernel32.CloseHandle(self._hmap)
            self._hmap = None
