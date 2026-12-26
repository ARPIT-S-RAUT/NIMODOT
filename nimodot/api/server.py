"""FastAPI local REST API + WebSocket stream running in a background thread."""
from __future__ import annotations

import asyncio
import json
import threading
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .. import __version__
from ..core.database import Database
from ..core.events import AppEventBus
from ..core.models import PinnedApp, SettingsPatch, WidgetConfig
from ..core.themes import list_themes
from ..services.media import MediaService
from ..services.monitor import SystemMonitorService


class LocalApiServer:
    def __init__(
        self,
        db: Database,
        bus: AppEventBus,
        monitor: SystemMonitorService,
        media: MediaService,
        port: int = 8765,
    ) -> None:
        self.db = db
        self.bus = bus
        self.monitor = monitor
        self.media = media
        self.port = port
        self._clients: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self.app = self._build_app()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def docs_url(self) -> str:
        return f"{self.url}/docs"

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def _build_app(self) -> FastAPI:
        app = FastAPI(
            title="NIMODOT Local API",
            description="Full-stack local REST & WebSocket control API for NIMODOT Windows Desktop Suite.",
            version=__version__,
        )
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["*"],
            allow_headers=["*"],
        )

        @app.get("/api/health")
        def health() -> dict[str, Any]:
            return {
                "status": "ok",
                "app": "NIMODOT",
                "version": __version__,
                "ws_clients": len(self._clients),
                "database": self.db.get_stats(),
            }

        @app.get("/api/themes")
        def themes() -> list[dict[str, Any]]:
            return list_themes()

        @app.get("/api/settings")
        def get_settings() -> dict[str, Any]:
            return self.db.load_settings().model_dump()

        @app.patch("/api/settings")
        def patch_settings(patch: SettingsPatch) -> dict[str, Any]:
            current = self.db.load_settings()
            updates = patch.model_dump(exclude_none=True)
            updated = current.model_copy(update=updates)
            self.db.save_settings(updated)
            self.bus.settings_changed.emit(updated)
            self.broadcast({"type": "settings", "data": updated.model_dump()})
            return updated.model_dump()

        @app.get("/api/telemetry")
        def get_telemetry() -> dict[str, Any]:
            return self.monitor.latest.model_dump()

        @app.get("/api/telemetry/history")
        def get_telemetry_history(limit: int = 60) -> list[dict[str, Any]]:
            return self.db.get_telemetry_history(limit=max(1, min(200, limit)))

        @app.get("/api/media")
        def get_media() -> dict[str, Any]:
            return self.media.latest.model_dump()

        @app.post("/api/media/{action}")
        def media_action(action: str) -> dict[str, str]:
            if action == "playpause":
                self.media.toggle_play_pause()
            elif action == "next":
                self.media.next_track()
            elif action == "prev":
                self.media.prev_track()
            else:
                raise HTTPException(status_code=400, detail="Unsupported action. Use playpause, next, or prev.")
            return {"status": "ok", "action": action}

        @app.get("/api/widgets")
        def get_widgets() -> list[dict[str, Any]]:
            return [w.model_dump() for w in self.db.get_widgets()]

        @app.put("/api/widgets/{widget_id}")
        def update_widget(widget_id: str, widget: WidgetConfig) -> dict[str, Any]:
            widget.id = widget_id
            self.db.upsert_widget(widget)
            self.bus.widgets_changed.emit()
            return widget.model_dump()

        @app.get("/api/pinned-apps")
        def get_pinned() -> list[dict[str, Any]]:
            return [a.model_dump() for a in self.db.get_pinned_apps()]

        @app.post("/api/pinned-apps")
        def add_pinned(app_item: PinnedApp) -> dict[str, Any]:
            self.db.upsert_pinned_app(app_item)
            self.bus.pinned_apps_changed.emit()
            return app_item.model_dump()

        @app.delete("/api/pinned-apps/{app_id}")
        def remove_pinned(app_id: str) -> dict[str, str]:
            self.db.delete_pinned_app(app_id)
            self.bus.pinned_apps_changed.emit()
            return {"status": "deleted", "id": app_id}

        @app.get("/api/shelf")
        def get_shelf() -> list[dict[str, Any]]:
            return [s.model_dump() for s in self.db.get_shelf()]

        @app.delete("/api/shelf")
        def clear_shelf() -> dict[str, str]:
            self.db.clear_shelf()
            self.bus.shelf_changed.emit()
            return {"status": "cleared"}

        @app.post("/api/companion/pet")
        def pet_companion() -> dict[str, Any]:
            s = self.db.load_settings()
            s.pet_count += 1
            self.db.save_settings(s)
            self.bus.pet_triggered.emit("Boop from API! ✨")
            return {"pet_count": s.pet_count, "message": "Nimo smiled!"}

        @app.websocket("/ws/live")
        async def ws_live(websocket: WebSocket) -> None:
            await websocket.accept()
            self._clients.add(websocket)
            self.bus.ws_clients_changed.emit(len(self._clients))
            try:
                await websocket.send_json({
                    "type": "hello",
                    "version": __version__,
                    "settings": self.db.load_settings().model_dump(),
                    "telemetry": self.monitor.latest.model_dump(),
                    "media": self.media.latest.model_dump(),
                })
                while True:
                    _ = await websocket.receive_text()
            except WebSocketDisconnect:
                pass
            except Exception:
                pass
            finally:
                self._clients.discard(websocket)
                self.bus.ws_clients_changed.emit(len(self._clients))

        return app

    def broadcast(self, payload: dict[str, Any]) -> None:
        if not self._loop or not self._clients:
            return
        text = json.dumps(payload)

        async def _send_all() -> None:
            dead: list[WebSocket] = []
            for ws in list(self._clients):
                try:
                    await ws.send_text(text)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self._clients.discard(ws)

        try:
            asyncio.run_coroutine_threadsafe(_send_all(), self._loop)
        except Exception:
            pass

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return

        def runner() -> None:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            config = uvicorn.Config(
                self.app,
                host="127.0.0.1",
                port=self.port,
                log_level="warning",
                log_config=None,
                use_colors=False,
                access_log=False,
            )
            self._server = uvicorn.Server(config)
            try:
                self._loop.run_until_complete(self._server.serve())
            except Exception:
                pass

        self._thread = threading.Thread(target=runner, name="NIMODOT-FastAPI", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server:
            self._server.should_exit = True
