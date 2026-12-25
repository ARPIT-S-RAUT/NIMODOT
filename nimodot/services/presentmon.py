"""Optional MIT-licensed Intel PresentMon FPS engine (no RTSS/Afterburner required).

Bundled inside NIMODOT-win-x64.exe (assets/tools/PresentMon.exe, ~980 KB).
- If NIMODOT is already running elevated: streams CSV straight via stdout.
- If NIMODOT is standard user (default): clicking 'Accurate FPS' launches ONLY
  the Intel-signed PresentMon.exe with a single UAC prompt, writing rolling CSV
  to %TEMP%\\nimodot_pm.csv which NIMODOT tails in real time without restarting.
"""
from __future__ import annotations

import csv
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from pathlib import Path

SESSION_NAME = "NIMODOT_PM"
TEMP_CSV = Path(tempfile.gettempdir()) / "nimodot_pm.csv"


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _find_bundled_presentmon() -> Path | None:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS) / "assets" / "tools" / "PresentMon.exe")
        candidates.append(Path(sys._MEIPASS) / "PresentMon.exe")
    here = Path(__file__).resolve()
    candidates.append(here.parent.parent.parent / "assets" / "tools" / "PresentMon.exe")
    for c in candidates:
        if c.exists() and c.is_file():
            return c
    return None


def _stage_presentmon() -> Path | None:
    src = _find_bundled_presentmon()
    if src is None:
        return None
    dst_dir = Path(os.environ.get("APPDATA", str(Path.home()))) / "NIMODOT"
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / "PresentMon.exe"
    try:
        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
            shutil.copy2(src, dst)
        return dst
    except PermissionError:
        return dst if dst.exists() else src
    except Exception:
        return src


class PresentMonService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._samples: dict[int, tuple[deque[float], str, float]] = {}
        self._proc: subprocess.Popen | None = None
        self._running = False
        self._thread: threading.Thread | None = None
        self._exe_path: Path | None = None
        self._status = "Off"

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def status(self) -> str:
        return self._status

    def is_bundled(self) -> bool:
        return _find_bundled_presentmon() is not None

    def start(self) -> tuple[bool, str]:
        if self._running:
            return True, self._status
        exe = _stage_presentmon()
        if exe is None:
            self._status = "Not bundled"
            return False, "PresentMon.exe not bundled in this build."
        self._exe_path = exe
        self._running = True

        if is_admin():
            try:
                cmd = [
                    str(exe),
                    "--output_stdout",
                    "--stop_existing_session",
                    "--session_name", SESSION_NAME,
                    "--no_console_stats",
                ]
                self._proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    creationflags=0x08000000,  # CREATE_NO_WINDOW
                    bufsize=1,
                )
                self._status = "PresentMon active"
                self._thread = threading.Thread(target=self._read_stdout, daemon=True, name="NIMODOT-PM-stdout")
                self._thread.start()
                return True, self._status
            except Exception as exc:
                self._running = False
                self._status = f"Error: {exc}"
                return False, self._status

        # Standard user: elevate ONLY the signed Intel PresentMon.exe to stream CSV into %TEMP%
        try:
            if TEMP_CSV.exists():
                try:
                    TEMP_CSV.unlink()
                except OSError:
                    pass
            args = (
                f'--output_file "{TEMP_CSV}" '
                f'--stop_existing_session '
                f'--session_name {SESSION_NAME} '
                f'--no_console_stats'
            )
            rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", str(exe), args, None, 0)
            if int(rc) <= 32:
                self._running = False
                self._status = "UAC cancelled"
                return False, "Admin prompt cancelled — using DWM/RTSS."
            self._status = "PresentMon starting…"
            self._thread = threading.Thread(target=self._tail_csv, daemon=True, name="NIMODOT-PM-csv")
            self._thread.start()
            return True, self._status
        except Exception as exc:
            self._running = False
            self._status = f"Error: {exc}"
            return False, self._status

    def _parse_header_indices(self, header: list[str]) -> tuple[int, int, int, int]:
        cols = {c.strip().lower(): i for i, c in enumerate(header)}
        i_app = cols.get("application", -1)
        i_pid = cols.get("processid", -1)
        i_ft = cols.get("msbetweenpresents", -1)
        if i_ft < 0:
            i_ft = cols.get("frametime", -1)
        i_disp = cols.get("msbetweendisplaychange", -1)
        return i_app, i_pid, i_ft, i_disp

    def _ingest_row(self, row: list[str], idx: tuple[int, int, int, int]) -> None:
        i_app, i_pid, i_ft, i_disp = idx
        if i_pid < 0 or i_ft < 0 or max(i_pid, i_ft) >= len(row):
            return
        try:
            pid = int(row[i_pid])
            ft_ms = float(row[i_ft])
            if (ft_ms <= 0 or ft_ms > 2000) and i_disp >= 0 and i_disp < len(row):
                ft_ms = float(row[i_disp])
            if ft_ms <= 0.1 or ft_ms > 2000:
                return
            app_raw = row[i_app] if (0 <= i_app < len(row)) else "Game"
            app_name = os.path.basename(app_raw).replace(".exe", "").replace(".EXE", "") or "Game"
            now = time.monotonic()
            with self._lock:
                entry = self._samples.get(pid)
                if entry is None:
                    dq: deque[float] = deque(maxlen=48)
                    dq.append(ft_ms)
                    self._samples[pid] = (dq, app_name, now)
                else:
                    entry[0].append(ft_ms)
                    self._samples[pid] = (entry[0], app_name, now)
        except (ValueError, IndexError):
            pass

    def _read_stdout(self) -> None:
        proc = self._proc
        if not proc or not proc.stdout:
            return
        idx: tuple[int, int, int, int] | None = None
        for line in proc.stdout:
            if not self._running:
                break
            line = line.strip()
            if not line:
                continue
            try:
                row = next(csv.reader([line]))
            except Exception:
                continue
            if idx is None:
                if "ProcessID" in row or "processid" in [c.lower() for c in row]:
                    idx = self._parse_header_indices(row)
                continue
            self._ingest_row(row, idx)
        self._running = False

    def _tail_csv(self) -> None:
        # Wait up to 8s for elevated PresentMon to create the CSV
        for _ in range(32):
            if not self._running:
                return
            if TEMP_CSV.exists():
                break
            time.sleep(0.25)
        if not TEMP_CSV.exists():
            self._running = False
            self._status = "PresentMon did not start"
            return

        self._status = "PresentMon active"
        idx: tuple[int, int, int, int] | None = None
        try:
            with open(TEMP_CSV, "r", encoding="utf-8", errors="ignore") as f:
                while self._running:
                    line = f.readline()
                    if not line:
                        time.sleep(0.05)
                        continue
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = next(csv.reader([line]))
                    except Exception:
                        continue
                    if idx is None:
                        if "ProcessID" in row or "processid" in [c.lower() for c in row]:
                            idx = self._parse_header_indices(row)
                        continue
                    self._ingest_row(row, idx)
        except Exception:
            pass
        finally:
            self._running = False

    def get_fps(self, foreground_pid: int) -> tuple[float, str] | None:
        if not self._running:
            return None
        now = time.monotonic()
        with self._lock:
            best_fg: tuple[float, str] | None = None
            best_any: tuple[float, float, str] | None = None
            for pid, (dq, name, ts) in list(self._samples.items()):
                if now - ts > 2.5 or len(dq) < 2:
                    continue
                avg_ms = sum(dq) / len(dq)
                if avg_ms <= 0.1:
                    continue
                fps = round(1000.0 / avg_ms, 1)
                if fps <= 0 or fps > 2000:
                    continue
                if pid == foreground_pid:
                    best_fg = (fps, f"PresentMon · {name}")
                    break
                if best_any is None or ts > best_any[0]:
                    best_any = (ts, fps, f"PresentMon · {name}")
        if best_fg is not None:
            return best_fg
        if best_any is not None:
            return (best_any[1], best_any[2])
        return None

    def stop(self) -> None:
        self._running = False
        if self._proc is not None:
            try:
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None
        if self._exe_path and self._exe_path.exists():
            try:
                subprocess.Popen(
                    [str(self._exe_path), "--terminate_existing_session", "--session_name", SESSION_NAME],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=0x08000000,
                )
            except Exception:
                pass
        with self._lock:
            self._samples.clear()
        self._status = "Off"
