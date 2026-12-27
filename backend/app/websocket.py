"""WebSocket connection manager for real-time updates on /ws/live."""

import asyncio
from datetime import datetime, timezone
import json
import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger("proofvend.ws")


def _json_default(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    return str(obj)


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)
        await self.send_personal(
            websocket,
            {
                "event": "connected",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "payload": {"message": "Connected to ProofVend 2.0 live stream"},
            },
        )

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections.discard(websocket)

    async def send_personal(self, websocket: WebSocket, message: dict[str, Any]) -> None:
        try:
            await websocket.send_text(json.dumps(message, default=_json_default))
        except Exception:
            await self.disconnect(websocket)

    async def broadcast(self, event: str, payload: dict[str, Any]) -> None:
        message = {
            "event": event,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": payload,
        }
        serialized = json.dumps(message, default=_json_default)
        async with self._lock:
            targets = list(self._connections)
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_text(serialized)
            except Exception as exc:
                logger.debug("Removing stale websocket client: %s", exc)
                stale.append(ws)
        if stale:
            async with self._lock:
                for ws in stale:
                    self._connections.discard(ws)

    @property
    def connection_count(self) -> int:
        return len(self._connections)


ws_manager = ConnectionManager()
