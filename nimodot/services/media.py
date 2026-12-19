"""Real native Windows GSMTC media sync (Spotify, YouTube, Chrome, Edge, Brave, VLC) with album art & cover glow."""
from __future__ import annotations

import asyncio
import colorsys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from ..core.database import get_data_dir
from ..core.models import MediaState
from . import win32


def _extract_dominant_color(img: QImage) -> str:
    """Computes a vibrant dominant hex color from album art pixels."""
    if img.isNull():
        return ""
    small = img.scaled(24, 24).convertToFormat(QImage.Format.Format_RGBA8888)
    best_r, best_g, best_b, weight_sum = 0.0, 0.0, 0.0, 0.0
    for y in range(small.height()):
        for x in range(small.width()):
            c = small.pixelColor(x, y)
            if c.alpha() < 120:
                continue
            r, g, b = c.red() / 255.0, c.green() / 255.0, c.blue() / 255.0
            _h, s, v = colorsys.rgb_to_hsv(r, g, b)
            if v < 0.14 or v > 0.96:
                continue
            # Prefer saturated vibrant colors so covers don't collapse to muddy grey
            w = 0.15 + s * s * 2.5
            best_r += r * w
            best_g += g * w
            best_b += b * w
            weight_sum += w
    if weight_sum <= 0.01:
        return "#7DD3FC"
    r, g, b = best_r / weight_sum, best_g / weight_sum, best_b / weight_sum
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    s = min(0.88, max(0.45, s * 1.18))
    v = min(0.95, max(0.65, v * 1.15))
    rr, gg, bb = colorsys.hsv_to_rgb(h, s, v)
    return f"#{int(rr * 255):02X}{int(gg * 255):02X}{int(bb * 255):02X}"


def _clean_app_name(aumid: str) -> str:
    if not aumid:
        return "Media"
    s = aumid.split("!")[0]
    if "." in s:
        s = s.rsplit(".", 1)[-1]
    if s.lower().endswith("exe"):
        s = s[:-3].rstrip(".")
    mapping = {
        "spotify": "Spotify",
        "chrome": "Chrome",
        "msedge": "Edge",
        "brave": "Brave",
        "firefox": "Firefox",
        "vlc": "VLC",
        "zunemusic": "Media Player",
    }
    low = s.lower()
    for k, label in mapping.items():
        if k in low:
            return label
    return s.title() or "Media"


class MediaService(QObject):
    def __init__(self, on_update) -> None:
        super().__init__()
        self._on_update = on_update
        self.latest = MediaState()
        self._running = True
        self._loop: asyncio.AbstractEventLoop | None = None
        self._manager = None
        self._last_thumb_key = ""
        self._cached_thumb = str(get_data_dir() / "cover_cache.png")
        self._cached_color = ""
        self._thread = threading.Thread(target=self._run_thread, name="NIMODOT-GSMTC", daemon=True)
        self._thread.start()

    def _run_thread(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._poll_forever())
        except Exception:
            pass

    async def _poll_forever(self) -> None:
        try:
            from winrt.windows.media.control import (
                GlobalSystemMediaTransportControlsSessionManager as GSMTCManager,
                GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
            )
            from winrt.windows.storage.streams import DataReader

            self._manager = await GSMTCManager.request_async()
        except Exception:
            # Fallback silently if WinRT unavailable
            while self._running:
                await asyncio.sleep(2.5)
            return

        while self._running:
            try:
                session = self._manager.get_current_session() if self._manager else None
                if not session:
                    # Try picking any playing session if current is idle
                    sessions = self._manager.get_sessions() if self._manager else []
                    for cand in sessions:
                        try:
                            pb = cand.get_playback_info()
                            if pb and pb.playback_status == PlaybackStatus.PLAYING:
                                session = cand
                                break
                        except Exception:
                            pass
                    if not session and sessions:
                        session = sessions[0]

                if not session:
                    if self.latest.has_session:
                        self.latest = MediaState()
                        self._last_thumb_key = ""
                        self._on_update(self.latest)
                    await asyncio.sleep(1.0)
                    continue

                props = await session.try_get_media_properties_async()
                pb = session.get_playback_info()
                tl = session.get_timeline_properties()

                title = (props.title or "").strip() if props else ""
                artist = (props.artist or "").strip() if props else ""
                if not title:
                    title = "Unknown Track"
                source = _clean_app_name(session.source_app_user_model_id or "")
                is_playing = bool(pb and pb.playback_status == PlaybackStatus.PLAYING)

                pos_s = 0.0
                dur_s = 0.0
                if tl:
                    try:
                        pos_s = max(0.0, tl.position.total_seconds())
                        dur_s = max(0.0, tl.end_time.total_seconds())
                    except Exception:
                        pass

                thumb_key = f"{title}|{artist}|{source}"
                thumb_path = self._cached_thumb if (thumb_key == self._last_thumb_key and Path(self._cached_thumb).exists()) else ""
                cover_color = self._cached_color if thumb_key == self._last_thumb_key else ""

                if thumb_key != self._last_thumb_key:
                    self._last_thumb_key = thumb_key
                    thumb_path = ""
                    cover_color = ""
                    if props and props.thumbnail:
                        try:
                            stream = await props.thumbnail.open_read_async()
                            size = int(stream.size)
                            if 0 < size < 6 * 1024 * 1024:
                                reader = DataReader(stream.get_input_stream_at(0))
                                await reader.load_async(size)
                                raw = bytearray(size)
                                reader.read_bytes(raw)
                                img = QImage.fromData(bytes(raw))
                                if not img.isNull():
                                    img.save(self._cached_thumb, "PNG")
                                    thumb_path = self._cached_thumb
                                    cover_color = _extract_dominant_color(img)
                                    self._cached_color = cover_color
                        except Exception:
                            pass

                self.latest = MediaState(
                    has_session=True,
                    is_playing=is_playing,
                    title=title,
                    artist=artist or source,
                    source_app=source,
                    cover_color=cover_color,
                    position_s=round(pos_s, 1),
                    duration_s=round(dur_s, 1),
                    thumbnail_path=thumb_path,
                )
                self._on_update(self.latest)
            except Exception:
                pass
            await asyncio.sleep(0.9)

    def _run_session_cmd(self, method_name: str, fallback_vk: int) -> None:
        if self._loop and self._manager:
            async def _exec() -> None:
                try:
                    sess = self._manager.get_current_session()
                    if sess:
                        fn = getattr(sess, method_name, None)
                        if fn:
                            await fn()
                            return
                except Exception:
                    pass
                win32.tap_key(fallback_vk)

            asyncio.run_coroutine_threadsafe(_exec(), self._loop)
        else:
            win32.tap_key(fallback_vk)

    def toggle_play_pause(self) -> None:
        self._run_session_cmd("try_toggle_play_pause_async", win32.VK_MEDIA_PLAY_PAUSE)

    def next_track(self) -> None:
        self._run_session_cmd("try_skip_next_async", win32.VK_MEDIA_NEXT_TRACK)

    def prev_track(self) -> None:
        self._run_session_cmd("try_skip_previous_async", win32.VK_MEDIA_PREV_TRACK)

    def refresh(self) -> None:
        pass

    def stop(self) -> None:
        self._running = False
