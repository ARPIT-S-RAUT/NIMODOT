"""Discord status & voice control service (window-title detection + hotkey/focus controls)."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass

import psutil
from PySide6.QtCore import QObject, QTimer, Signal

from . import win32

WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)


@dataclass
class DiscordState:
    running: bool = False
    server_or_view: str = "Not running"
    channel: str = ""
    mic_muted: bool = False
    deafened: bool = False
    window_hwnd: int = 0


class DiscordService(QObject):
    state_changed = Signal(object)

    def __init__(self, mute_hotkey: str = "ctrl+shift+m", deafen_hotkey: str = "ctrl+shift+d") -> None:
        super().__init__()
        self.mute_hotkey = mute_hotkey
        self.deafen_hotkey = deafen_hotkey
        self.state = DiscordState()

        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()

    def reconfigure(self, mute_hotkey: str, deafen_hotkey: str) -> None:
        self.mute_hotkey = mute_hotkey.strip() or "ctrl+shift+m"
        self.deafen_hotkey = deafen_hotkey.strip() or "ctrl+shift+d"

    def refresh(self) -> None:
        running = False
        discord_pids: set[int] = set()
        try:
            for p in psutil.process_iter(["pid", "name"]):
                if (p.info.get("name") or "").lower() == "discord.exe":
                    running = True
                    discord_pids.add(int(p.info["pid"]))
        except Exception:
            pass

        title = ""
        hwnd_found = 0
        if discord_pids:
            def cb(hwnd, _lp) -> bool:
                nonlocal title, hwnd_found
                if not win32.user32.IsWindowVisible(hwnd):
                    return True
                pid = wintypes.DWORD()
                win32.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value not in discord_pids:
                    return True
                ln = win32.user32.GetWindowTextLengthW(hwnd)
                if ln <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(ln + 1)
                win32.user32.GetWindowTextW(hwnd, buf, ln + 1)
                t = buf.value.strip()
                if "discord" in t.lower():
                    title = t
                    hwnd_found = int(hwnd)
                    return False
                return True

            win32.user32.EnumWindows(WNDENUMPROC(cb), 0)

        server = "Not running"
        channel = ""
        if running:
            # Parse common Discord titles: "#general | My Server - Discord" or "@User - Discord"
            clean = title.replace(" - Discord", "").strip()
            if " | " in clean:
                parts = clean.split(" | ", 1)
                channel = parts[0].strip()
                server = parts[1].strip()
            elif clean and clean.lower() != "discord":
                server = clean
            else:
                server = "Discord Ready"
                channel = "Open a voice channel"

        self.state.running = running
        self.state.server_or_view = server
        self.state.channel = channel
        self.state.window_hwnd = hwnd_found
        self.state_changed.emit(DiscordState(**self.state.__dict__))

    def toggle_mute(self) -> None:
        self.state.mic_muted = not self.state.mic_muted
        win32.send_hotkey(self.mute_hotkey)
        self.state_changed.emit(DiscordState(**self.state.__dict__))

    def toggle_deafen(self) -> None:
        self.state.deafened = not self.state.deafened
        if self.state.deafened:
            self.state.mic_muted = True
        win32.send_hotkey(self.deafen_hotkey)
        self.state_changed.emit(DiscordState(**self.state.__dict__))

    def focus_discord(self) -> None:
        if self.state.window_hwnd:
            win32.user32.ShowWindow(self.state.window_hwnd, win32.SW_RESTORE)
            win32.user32.SetForegroundWindow(self.state.window_hwnd)
        else:
            win32.launch_target("discord://")

    def stop(self) -> None:
        self._timer.stop()
