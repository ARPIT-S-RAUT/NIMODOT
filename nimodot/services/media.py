"""Media playback service using native Windows media keys + active player detection."""
from __future__ import annotations

import psutil
from PySide6.QtCore import QObject, QTimer

from ..core.models import MediaState
from . import win32

KNOWN_PLAYERS = {
    "spotify.exe": "Spotify",
    "vlc.exe": "VLC",
    "music.ui.exe": "Media Player",
    "wmplayer.exe": "Media Player",
    "chrome.exe": "Chrome",
    "msedge.exe": "Edge",
    "firefox.exe": "Firefox",
    "brave.exe": "Brave",
}


class MediaService(QObject):
    def __init__(self, on_update) -> None:
        super().__init__()
        self._on_update = on_update
        self._is_playing = False
        self.latest = MediaState()

        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()

    def refresh(self) -> None:
        title = "Nothing playing"
        artist = "Tap Play or open Spotify / YouTube"
        source = ""
        has_session = False

        # Detect known media apps with readable window titles
        try:
            active = win32.get_active_window_title()
            for marker, app_name in (
                (" - YouTube", "YouTube"),
                ("Spotify", "Spotify"),
                ("VLC media player", "VLC"),
                ("SoundCloud", "SoundCloud"),
                ("YouTube Music", "YT Music"),
            ):
                if marker.lower() in active.lower():
                    cleaned = active.replace(f" - {marker}", "").replace(marker, "").strip(" -|")
                    title = cleaned or active
                    artist = f"Active in {app_name}"
                    source = app_name
                    has_session = True
                    break

            if not has_session:
                for p in psutil.process_iter(["name"]):
                    pname = (p.info.get("name") or "").lower()
                    if pname == "spotify.exe":
                        title = "Spotify"
                        artist = "Media controls ready"
                        source = "Spotify"
                        has_session = True
                        break
                    if pname == "vlc.exe":
                        title = "VLC Media Player"
                        artist = "Media controls ready"
                        source = "VLC"
                        has_session = True
                        break
        except Exception:
            pass

        self.latest = MediaState(
            has_session=has_session,
            is_playing=self._is_playing if has_session else False,
            title=title,
            artist=artist,
            source_app=source,
        )
        self._on_update(self.latest)

    def toggle_play_pause(self) -> None:
        win32.tap_key(win32.VK_MEDIA_PLAY_PAUSE)
        self._is_playing = not self._is_playing
        self.latest.is_playing = self._is_playing
        self.latest.has_session = True
        if self.latest.title == "Nothing playing":
            self.latest.title = "Media Playback"
            self.latest.artist = "Controlled via Windows Media Keys"
        self._on_update(self.latest)

    def next_track(self) -> None:
        win32.tap_key(win32.VK_MEDIA_NEXT_TRACK)
        self._is_playing = True
        self.refresh()

    def prev_track(self) -> None:
        win32.tap_key(win32.VK_MEDIA_PREV_TRACK)
        self._is_playing = True
        self.refresh()

    def stop(self) -> None:
        self._timer.stop()
