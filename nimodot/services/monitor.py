"""System, GPU, and Gaming FPS / frame-time telemetry service."""
from __future__ import annotations

import ctypes
import os
import shutil
import struct
import subprocess
import threading
import time
from ctypes import wintypes

import psutil
from PySide6.QtCore import QObject, QTimer

from ..core.models import SystemTelemetry
from . import audio, win32
from .presentmon import PresentMonService

_kernel32 = ctypes.windll.kernel32
_user32 = ctypes.windll.user32
_dwmapi = ctypes.windll.dwmapi

_kernel32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.OpenFileMappingW.restype = ctypes.c_void_p
_kernel32.MapViewOfFile.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
_kernel32.MapViewOfFile.restype = ctypes.c_void_p
_kernel32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
_kernel32.UnmapViewOfFile.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
_kernel32.CloseHandle.restype = wintypes.BOOL
_kernel32.GetTickCount.restype = wintypes.DWORD
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD

FILE_MAP_READ = 0x0004


class _UNSIGNED_RATIO(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("uiNumerator", wintypes.UINT), ("uiDenominator", wintypes.UINT)]


class _DWM_TIMING_INFO(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("rateRefresh", _UNSIGNED_RATIO),
        ("qpcRefreshPeriod", ctypes.c_uint64),
        ("rateCompose", _UNSIGNED_RATIO),
        ("qpcVBlank", ctypes.c_uint64),
        ("cRefresh", ctypes.c_uint64),
        ("cDXRefresh", wintypes.UINT),
        ("qpcCompose", ctypes.c_uint64),
        ("cFrame", ctypes.c_uint64),
        ("cDXPresent", wintypes.UINT),
        ("cRefreshFrame", ctypes.c_uint64),
        ("cFrameSubmitted", ctypes.c_uint64),
        ("cDXPresentSubmitted", wintypes.UINT),
        ("cFrameConfirmed", ctypes.c_uint64),
        ("cDXPresentConfirmed", wintypes.UINT),
        ("cRefreshConfirmed", ctypes.c_uint64),
        ("cDXRefreshConfirmed", wintypes.UINT),
        ("cFramesLate", ctypes.c_uint64),
        ("cFramesOutstanding", wintypes.UINT),
        ("cFrameDisplayed", ctypes.c_uint64),
        ("qpcFrameDisplayed", ctypes.c_uint64),
        ("cRefreshFrameDisplayed", ctypes.c_uint64),
        ("cFrameComplete", ctypes.c_uint64),
        ("qpcFrameComplete", ctypes.c_uint64),
        ("cFramePending", ctypes.c_uint64),
        ("qpcFramePending", ctypes.c_uint64),
        ("cFramesDisplayed", ctypes.c_uint64),
        ("cFramesComplete", ctypes.c_uint64),
        ("cFramesPending", ctypes.c_uint64),
        ("cFramesAvailable", ctypes.c_uint64),
        ("cFramesDropped", ctypes.c_uint64),
        ("cFramesMissed", ctypes.c_uint64),
        ("cRefreshNextDisplayed", ctypes.c_uint64),
        ("cRefreshNextPresented", ctypes.c_uint64),
        ("cRefreshesDisplayed", ctypes.c_uint64),
        ("cRefreshesPresented", ctypes.c_uint64),
        ("cRefreshStarted", ctypes.c_uint64),
        ("cPixelsReceived", ctypes.c_uint64),
        ("cPixelsDrawn", ctypes.c_uint64),
        ("cBuffersEmpty", ctypes.c_uint64),
    ]


def _get_dwm_frame_count() -> int | None:
    try:
        ti = _DWM_TIMING_INFO()
        ti.cbSize = ctypes.sizeof(_DWM_TIMING_INFO)
        if _dwmapi.DwmGetCompositionTimingInfo(None, ctypes.byref(ti)) == 0:
            return int(ti.cFrame)
    except Exception:
        pass
    return None


def _get_foreground_pid() -> int:
    try:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return 0
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value)
    except Exception:
        return 0


def _read_rtss_fps() -> tuple[float, str] | None:
    """Reads real live game FPS from RTSSSharedMemoryV2 (exact offset 268, foreground PID priority)."""
    hmap = _kernel32.OpenFileMappingW(FILE_MAP_READ, False, "RTSSSharedMemoryV2")
    if not hmap:
        return None
    view = _kernel32.MapViewOfFile(hmap, FILE_MAP_READ, 0, 0, 0)
    if not view:
        _kernel32.CloseHandle(hmap)
        return None
    try:
        sig = ctypes.string_at(view, 4)
        if sig != b"RTSS":
            return None
        _ver, entry_size, arr_offset, arr_count = struct.unpack("<IIII", ctypes.string_at(view + 4, 16))
        if arr_count == 0 or entry_size < 284 or arr_count > 256:
            return None

        now_ms = int(_kernel32.GetTickCount()) & 0xFFFFFFFF
        fg_pid = _get_foreground_pid()
        best_fg: tuple[float, str] | None = None
        best_any: tuple[int, float, str] | None = None  # (t1, fps, name)

        for idx in range(arr_count):
            pos = arr_offset + idx * entry_size
            entry = ctypes.string_at(view + pos, 284)
            pid = struct.unpack_from("<I", entry, 0)[0]
            if pid == 0:
                continue
            # Exact RTSS_SHARED_MEMORY_APP_ENTRY offsets:
            # 0=dwProcessID(4), 4=szName(260), 264=dwFlags(4), 268=dwTime0, 272=dwTime1, 276=dwFrames, 280=dwFrameTime(us)
            t0, t1, frames, frame_time_us = struct.unpack_from("<IIII", entry, 268)
            age_ms = (now_ms - t1) & 0xFFFFFFFF
            if t1 == 0 or age_ms > 2500:
                continue  # Ignore stale entries from closed/idle games

            fps = 0.0
            dt_ms = (t1 - t0) & 0xFFFFFFFF
            if frames > 0 and 0 < dt_ms < 10000:
                fps = round(frames * 1000.0 / dt_ms, 1)
            elif frame_time_us > 0:
                fps = round(1_000_000.0 / frame_time_us, 1)

            if fps <= 0.0 or fps > 2000.0:
                continue

            raw_name = entry[4:264].split(b"\x00", 1)[0].decode("latin-1", errors="ignore")
            exe = os.path.basename(raw_name).replace(".exe", "").replace(".EXE", "") or "Game"
            if pid == fg_pid:
                best_fg = (fps, f"RTSS · {exe}")
                break
            if best_any is None or t1 > best_any[0]:
                best_any = (t1, fps, f"RTSS · {exe}")

        if best_fg is not None:
            return best_fg
        if best_any is not None:
            return (best_any[1], best_any[2])
    except Exception:
        return None
    finally:
        _kernel32.UnmapViewOfFile(view)
        _kernel32.CloseHandle(hmap)
    return None


class SystemMonitorService(QObject):
    def __init__(self, on_update, interval_ms: int = 1000) -> None:
        super().__init__()
        self._on_update = on_update
        self._own_pid = os.getpid()
        self._nvidia_smi = shutil.which("nvidia-smi")
        self._gpu_percent: float | None = None
        self._gpu_temp: float | None = None
        self._gpu_name: str = ""
        self._volume = 65
        self._muted = False
        self._refresh_hz = win32.get_display_refresh_hz()
        self._last_net = psutil.net_io_counters()
        self._last_net_ts = time.time()
        self._last_dwm_frame = _get_dwm_frame_count()
        self._last_dwm_ts = time.monotonic()
        self._sample_count = 0
        self.presentmon = PresentMonService()
        self.latest = SystemTelemetry(refresh_hz=self._refresh_hz)

        # Warm up psutil CPU counter
        psutil.cpu_percent(interval=None)

        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.sample)
        self._timer.start()
        self.sample()

    def _poll_gpu_async(self) -> None:
        if not self._nvidia_smi:
            return

        def worker() -> None:
            try:
                out = subprocess.check_output(
                    [
                        self._nvidia_smi,
                        "--query-gpu=name,utilization.gpu,temperature.gpu",
                        "--format=csv,noheader,nounits",
                    ],
                    timeout=1.5,
                    creationflags=0x08000000,  # CREATE_NO_WINDOW
                    text=True,
                ).strip()
                if out:
                    parts = [p.strip() for p in out.splitlines()[0].split(",")]
                    if len(parts) >= 3:
                        self._gpu_name = parts[0]
                        self._gpu_percent = float(parts[1])
                        self._gpu_temp = float(parts[2])
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def sample(self) -> None:
        now = time.time()
        self._sample_count += 1
        if self._sample_count % 3 == 1:
            self._poll_gpu_async()

        cpu = psutil.cpu_percent(interval=None)
        vm = psutil.virtual_memory()
        bat = psutil.sensors_battery()

        # Network throughput delta
        cur_net = psutil.net_io_counters()
        dt = max(0.1, now - self._last_net_ts)
        down_mbps = max(0.0, (cur_net.bytes_recv - self._last_net.bytes_recv) * 8 / (dt * 1_000_000))
        up_mbps = max(0.0, (cur_net.bytes_sent - self._last_net.bytes_sent) * 8 / (dt * 1_000_000))
        self._last_net = cur_net
        self._last_net_ts = now

        # Sync real Windows Core Audio volume & mute
        try:
            self._volume, self._muted = audio.get_master_volume()
        except Exception:
            pass

        # FPS telemetry: RTSS (zero-admin) -> bundled PresentMon (no RTSS needed) -> live DWM frame delta
        rtss = _read_rtss_fps()
        pm = self.presentmon.get_fps(_get_foreground_pid()) if self.presentmon.is_running else None
        fullscreen = win32.is_foreground_fullscreen(self._own_pid)
        mono_now = time.monotonic()
        cur_dwm_frame = _get_dwm_frame_count()
        dwm_fps: float | None = None
        if cur_dwm_frame is not None and self._last_dwm_frame is not None:
            dt_dwm = max(0.1, mono_now - self._last_dwm_ts)
            df = cur_dwm_frame - self._last_dwm_frame
            if 0 <= df < 5000:
                dwm_fps = round(df / dt_dwm, 1)
        if cur_dwm_frame is not None:
            self._last_dwm_frame = cur_dwm_frame
            self._last_dwm_ts = mono_now

        self._refresh_hz = win32.get_display_refresh_hz()
        if rtss is not None:
            fps, source = rtss
        elif pm is not None:
            fps, source = pm
        elif dwm_fps is not None:
            fps = min(float(self._refresh_hz), dwm_fps) if dwm_fps > 0 else 0.0
            source = "DWM (click Accurate FPS)" if fullscreen else "DWM Live"
        else:
            fps = 0.0
            source = "Click Accurate FPS"

        frame_ms = round(1000.0 / fps, 1) if fps > 0.1 else 0.0

        snap = SystemTelemetry(
            cpu_percent=round(cpu, 1),
            ram_percent=round(vm.percent, 1),
            ram_used_gb=round((vm.total - vm.available) / (1024 ** 3), 1),
            ram_total_gb=round(vm.total / (1024 ** 3), 1),
            gpu_percent=self._gpu_percent,
            gpu_temp_c=self._gpu_temp,
            gpu_name=self._gpu_name,
            fps_estimate=fps,
            frame_time_ms=frame_ms,
            fps_source=source,
            refresh_hz=self._refresh_hz,
            fullscreen_app=fullscreen,
            active_window=win32.get_active_window_title(),
            has_battery=bat is not None,
            battery_percent=int(round(bat.percent)) if bat else 100,
            is_charging=bool(bat.power_plugged) if bat else True,
            net_down_mbps=round(down_mbps, 2),
            net_up_mbps=round(up_mbps, 2),
            volume_percent=self._volume,
            is_muted=self._muted,
            timestamp=now,
        )
        self.latest = snap
        self._on_update(snap)

    def set_volume(self, percent: int) -> None:
        v = max(0, min(100, int(percent)))
        audio.set_master_volume(v)
        self._volume = v
        if v > 0 and self._muted:
            audio.set_master_mute(False)
            self._muted = False
        self.latest.volume_percent = self._volume
        self.latest.is_muted = self._muted
        self._on_update(self.latest)

    def toggle_mute(self) -> None:
        new_m = not self._muted
        if not audio.set_master_mute(new_m):
            win32.tap_key(win32.VK_VOLUME_MUTE)
        self._muted = new_m
        self.latest.is_muted = self._muted
        self._on_update(self.latest)

    def step_volume(self, delta: int) -> None:
        self.set_volume(self._volume + delta)

    def toggle_presentmon(self) -> tuple[bool, str]:
        if self.presentmon.is_running:
            self.presentmon.stop()
            return True, "Accurate FPS off"
        return self.presentmon.start()

    def stop(self) -> None:
        self._timer.stop()
        self.presentmon.stop()
