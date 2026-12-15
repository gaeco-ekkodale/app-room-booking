# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""The progress hub ``/hubs/progress``: SignalR's JSON protocol over WebSockets.

The event ``ProgressChanged`` carries every stream of :mod:`app.progress`: on connecting, then
whenever it changed, at most every 500 ms. It needs no login - it carries counts and ids only.
Only what ``@microsoft/signalr`` needs is implemented: negotiate (version 1), the handshake,
invocations to the client, pings and close.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..progress import ProgressBoard, board

logger = logging.getLogger(__name__)

router = APIRouter(tags=["progress"])

PATH = "/hubs/progress"
SEPARATOR = "\x1e"
EVENT = "ProgressChanged"
INVOCATION, PING, CLOSE = 1, 6, 7
#: At most one message per this interval, whatever changes.
THROTTLE_S = 0.5
#: Keeps the connection alive; the client gives up after 30 s of silence.
PING_S = 15.0


def frame(message: dict) -> str:
    return json.dumps(message, separators=(",", ":")) + SEPARATOR


class ProgressHub:
    def __init__(self, progress: ProgressBoard = board):
        self.progress = progress
        self.connections: set[WebSocket] = set()

    def message(self) -> str:
        return frame({"type": INVOCATION, "target": EVENT, "arguments": [self.progress.snapshot()]})

    async def serve(self, websocket: WebSocket) -> None:
        await websocket.accept()
        try:
            handshake = await websocket.receive_text()
            request = json.loads(handshake.split(SEPARATOR, 1)[0] or "{}")
            if request.get("protocol") != "json":
                await websocket.send_text(frame({"error": "Only the json protocol is supported."}))
                await websocket.close()
                return
            await websocket.send_text(frame({}))
            await websocket.send_text(self.message())
            self.connections.add(websocket)
            pinger = asyncio.create_task(self._ping(websocket))
            try:
                while True:
                    for part in (await websocket.receive_text()).split(SEPARATOR):
                        if part and json.loads(part).get("type") == CLOSE:
                            return
            finally:
                pinger.cancel()
        except (WebSocketDisconnect, ValueError):
            pass
        finally:
            self.connections.discard(websocket)

    async def _ping(self, websocket: WebSocket) -> None:
        with contextlib.suppress(Exception):
            while True:
                await asyncio.sleep(PING_S)
                await websocket.send_text(frame({"type": PING}))

    async def broadcast(self) -> None:
        """Sends the streams to every connection whenever they changed, at most every 500 ms."""
        while True:
            await self.progress.changed.wait()
            self.progress.changed.clear()
            text = self.message()
            for websocket in list(self.connections):
                try:
                    await websocket.send_text(text)
                except Exception:  # noqa: BLE001 - a closed connection is dropped
                    self.connections.discard(websocket)
            await asyncio.sleep(THROTTLE_S)


hub = ProgressHub()


@router.post(f"{PATH}/negotiate", include_in_schema=False)
async def negotiate() -> dict:
    token = str(uuid.uuid4())
    return {
        "negotiateVersion": 1,
        "connectionId": token,
        "connectionToken": token,
        "availableTransports": [{"transport": "WebSockets", "transferFormats": ["Text"]}],
    }


@router.websocket(PATH)
async def progress(websocket: WebSocket) -> None:
    await hub.serve(websocket)
