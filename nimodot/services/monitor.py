"""System, GPU, and Gaming FPS / frame-time telemetry service."""
from __future__ import annotations

import mmap
import os
import shutil
import struct
import subprocess
import threading
import time

import psutil
from PySide6.QtCore import QObject, QTimer

from ..core.models import SystemTelemetry
from . import audio, win32


def _read_rtss_fps() -> float | None:
    """Reads live game FPS from RivaTuner Statistics Server shared memory if running."""
    try:
        with mmap.mmap(-1, 65536, tagname="RTSSSharedMemoryV2", access=mmap.ACCESS_READ) as mm:
            sig = mm.read(4)
            if sig != b"RTSS":
                return None
            # Header layout: sig(4), ver(4), appEntrySize(4), appArrOffset(4), appArrSize(4)
            mm.seek(4)
            _ver, entry_size, arr_offset, arr_count = struct.unpack("<IIII", mm.read(16))
            if arr_count == 0 or entry_size < 280 or arr_count > 256:
                return None
            # Scan active entries for non-zero framerate
            for idx in range(min(arr_count, 32)):
                pos = arr_offset + idx * entry_size
                if pos + 296 > len(mm):
                    break
                mm.seek(pos)
                _pid = struct.unpack("<I", mm.read(4))[0]
                if _pid == 0:
                    continue
                # Offset 272 in RTSS_SHARED_MEMORY_APP_ENTRY holds frames/sec (dwTime0, dwTime1, dwFrames, dwFrameTime)
                mm.seek(pos + 272)
                t0, t1, frames, frame_time_us = struct.unpack("<IIII", mm.read(16))
                if frame_time_us > 0:
                    return round(1_000_000.0 / frame_time_us, 1)
                if frames > 0 and t1 > t0:
                    return round(frames * 1000.0 / (t1 - t0), 1)
    except Exception:
        return None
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
        self._sample_count = 0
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

        # FPS telemetry: real RTSS hook first, otherwise live display refresh pacing
        rtss_fps = _read_rtss_fps()
        fullscreen = win32.is_foreground_fullscreen(self._own_pid)
        if rtss_fps is not None:
            fps = rtss_fps
            source = "RTSS"
        else:
            self._refresh_hz = win32.get_display_refresh_hz()
            # Smooth realistic load-aware frame pacing estimate when no injector hook is running
            load_factor = 1.0
            if cpu > 88:
                load_factor = max(0.55, 1.0 - (cpu - 88) * 0.025)
            fps = round(self._refresh_hz * load_factor, 1)
            source = "DWM Hz"

        frame_ms = round(1000.0 / max(1.0, fps), 1)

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

    def stop(self) -> None:
        self._timer.stop()
