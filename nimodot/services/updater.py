"""Automatic GitHub Releases update checker for NIMODOT."""
from __future__ import annotations

import json
import threading
import urllib.request
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

from .. import __version__

RELEASES_API = "https://api.github.com/repos/ARPIT-S-RAUT/NIMODOT/releases/latest"


@dataclass
class UpdateInfo:
    version: str
    download_url: str
    release_url: str
    notes: str = ""


def _parse_ver(v: str) -> tuple[int, ...]:
    clean = v.strip().lstrip("vV").split("-")[0]
    parts = []
    for tok in clean.split("."):
        try:
            parts.append(int(tok))
        except ValueError:
            parts.append(0)
    return tuple(parts or [0])


class UpdateChecker(QObject):
    update_available = Signal(object)  # UpdateInfo
    up_to_date = Signal(str)

    def __init__(self, auto_check: bool = True) -> None:
        super().__init__()
        self.latest: UpdateInfo | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(4 * 60 * 60 * 1000)  # Check every 4 hours
        self._timer.timeout.connect(self.check_async)
        if auto_check:
            QTimer.singleShot(3500, self.check_async)
            self._timer.start()

    def check_async(self) -> None:
        def worker() -> None:
            try:
                req = urllib.request.Request(
                    RELEASES_API,
                    headers={"User-Agent": f"NIMODOT/{__version__}", "Accept": "application/vnd.github+json"},
                )
                with urllib.request.urlopen(req, timeout=6.0) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                tag = str(data.get("tag_name") or "").strip()
                if not tag:
                    return
                if _parse_ver(tag) > _parse_ver(__version__):
                    dl = str(data.get("html_url") or "https://github.com/ARPIT-S-RAUT/NIMODOT/releases/latest")
                    for asset in data.get("assets") or []:
                        name = str(asset.get("name") or "").lower()
                        if name.endswith(".exe"):
                            dl = str(asset.get("browser_download_url") or dl)
                            break
                    info = UpdateInfo(
                        version=tag.lstrip("vV"),
                        download_url=dl,
                        release_url=str(data.get("html_url") or dl),
                        notes=str(data.get("body") or "")[:300],
                    )
                    self.latest = info
                    self.update_available.emit(info)
                else:
                    self.up_to_date.emit(__version__)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def stop(self) -> None:
        self._timer.stop()
