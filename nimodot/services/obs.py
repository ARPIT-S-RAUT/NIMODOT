"""Lightweight OBS Studio WebSocket v5 client (zero extra dependencies, uses websockets)."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import threading
import uuid
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal


@dataclass
class ObsState:
    connected: bool = False
    recording: bool = False
    streaming: bool = False
    record_timecode: str = "00:00:00"
    mic_name: str = ""
    mic_muted: bool = False
    status_text: str = "Offline"


class ObsService(QObject):
    state_changed = Signal(object)  # ObsState

    def __init__(self, host: str = "127.0.0.1", port: int = 4455, password: str = "") -> None:
        super().__init__()
        self.host = host
        self.port = port
        self.password = password
        self.state = ObsState()
        self._running = True
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ws = None
        self._thread = threading.Thread(target=self._run_loop, name="NIMODOT-OBS", daemon=True)
        self._thread.start()

    def reconfigure(self, host: str, port: int, password: str) -> None:
        self.host = host.strip() or "127.0.0.1"
        self.port = int(port)
        self.password = password
        if self._ws and self._loop:
            asyncio.run_coroutine_threadsafe(self._ws.close(), self._loop)

    def _emit(self) -> None:
        self.state_changed.emit(ObsState(**self.state.__dict__))

    def _run_loop(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._connect_forever())

    async def _connect_forever(self) -> None:
        import websockets

        while self._running:
            url = f"ws://{self.host}:{self.port}"
            try:
                async with websockets.connect(url, open_timeout=2.0, ping_interval=10) as ws:
                    self._ws = ws
                    hello = json.loads(await ws.recv())
                    ident: dict = {"op": 1, "d": {"rpcVersion": 1}}
                    auth = hello.get("d", {}).get("authentication")
                    if auth and self.password:
                        secret = base64.b64encode(
                            hashlib.sha256((self.password + auth["salt"]).encode("utf-8")).digest()
                        ).decode("utf-8")
                        auth_resp = base64.b64encode(
                            hashlib.sha256((secret + auth["challenge"]).encode("utf-8")).digest()
                        ).decode("utf-8")
                        ident["d"]["authentication"] = auth_resp
                    await ws.send(json.dumps(ident))
                    _identified = json.loads(await ws.recv())

                    self.state.connected = True
                    self.state.status_text = "Connected"
                    self._emit()

                    # Initial queries
                    await self._request("GetRecordStatus")
                    await self._request("GetStreamStatus")
                    await self._request("GetInputList", {"inputKind": "wasapi_input_capture"})

                    poll_tick = 0
                    while self._running:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                            self._handle_message(json.loads(raw))
                        except asyncio.TimeoutError:
                            poll_tick += 1
                            await self._request("GetRecordStatus")
                            if poll_tick % 3 == 0:
                                await self._request("GetStreamStatus")
                                if self.state.mic_name:
                                    await self._request("GetInputMute", {"inputName": self.state.mic_name})
            except Exception:
                self._ws = None
                if self.state.connected or self.state.status_text != "Offline":
                    self.state = ObsState(connected=False, status_text="Offline")
                    self._emit()
                await asyncio.sleep(3.5)

    async def _request(self, req_type: str, data: dict | None = None) -> None:
        if not self._ws:
            return
        payload: dict = {
            "op": 6,
            "d": {
                "requestType": req_type,
                "requestId": uuid.uuid4().hex[:8],
            },
        }
        if data:
            payload["d"]["requestData"] = data
        try:
            await self._ws.send(json.dumps(payload))
        except Exception:
            pass

    def _handle_message(self, msg: dict) -> None:
        op = msg.get("op")
        d = msg.get("d", {})
        if op == 7:  # RequestResponse
            rtype = d.get("requestType")
            resp = d.get("responseData") or {}
            changed = False
            if rtype == "GetRecordStatus":
                rec = bool(resp.get("outputActive", False))
                tc = str(resp.get("outputTimecode", "00:00:00"))[:8]
                if rec != self.state.recording or tc != self.state.record_timecode:
                    self.state.recording = rec
                    self.state.record_timecode = tc
                    changed = True
            elif rtype == "GetStreamStatus":
                st = bool(resp.get("outputActive", False))
                if st != self.state.streaming:
                    self.state.streaming = st
                    changed = True
            elif rtype == "GetInputList":
                inputs = resp.get("inputs") or []
                if inputs:
                    self.state.mic_name = str(inputs[0].get("inputName") or "")
                    changed = True
                    if self._loop and self.state.mic_name:
                        asyncio.run_coroutine_threadsafe(
                            self._request("GetInputMute", {"inputName": self.state.mic_name}),
                            self._loop,
                        )
            elif rtype == "GetInputMute":
                muted = bool(resp.get("inputMuted", False))
                if muted != self.state.mic_muted:
                    self.state.mic_muted = muted
                    changed = True
            if changed:
                self._emit()
        elif op == 5:  # Event
            etype = d.get("eventType")
            ed = d.get("eventData") or {}
            if etype == "RecordStateChanged":
                self.state.recording = bool(ed.get("outputActive", False))
                self._emit()
            elif etype == "StreamStateChanged":
                self.state.streaming = bool(ed.get("outputActive", False))
                self._emit()
            elif etype == "InputMuteStateChanged" and ed.get("inputName") == self.state.mic_name:
                self.state.mic_muted = bool(ed.get("inputMuted", False))
                self._emit()

    def toggle_record(self) -> None:
        if self._ws and self._loop:
            asyncio.run_coroutine_threadsafe(self._request("ToggleRecord"), self._loop)

    def toggle_stream(self) -> None:
        if self._ws and self._loop:
            asyncio.run_coroutine_threadsafe(self._request("ToggleStream"), self._loop)

    def toggle_mic_mute(self) -> None:
        if self._ws and self._loop and self.state.mic_name:
            asyncio.run_coroutine_threadsafe(
                self._request("ToggleInputMute", {"inputName": self.state.mic_name}),
                self._loop,
            )

    def stop(self) -> None:
        self._running = False
        if self._ws and self._loop:
            try:
                asyncio.run_coroutine_threadsafe(self._ws.close(), self._loop)
            except Exception:
                pass
