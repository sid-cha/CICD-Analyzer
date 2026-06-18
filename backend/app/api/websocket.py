"""
api/websocket.py
-------------------
Real-time push of build status changes to connected dashboard clients.
Sync (REST or Celery task) calls `broadcast_build_update()` after writing
a build to the DB; every connected WebSocket client gets the update
immediately instead of polling.

Connection manager is in-process (a plain list of open sockets) -- fine
for a single backend instance. If you run multiple API replicas behind a
load balancer, swap this for Redis pub/sub (REDIS_URL is already wired up
in config.py for exactly this) so a broadcast from one replica reaches
clients connected to another.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(tags=["websocket"])


class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict) -> None:
        payload = json.dumps(message)
        dead_connections = []
        for connection in self.active_connections:
            try:
                await connection.send_text(payload)
            except Exception:  # noqa: BLE001 -- a dead socket shouldn't block broadcasting to live ones
                dead_connections.append(connection)
        for dead in dead_connections:
            self.disconnect(dead)


manager = ConnectionManager()


@router.websocket("/ws/pipeline-updates")
async def pipeline_updates(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            # Clients don't need to send anything; this just keeps the
            # connection open and lets us detect disconnects promptly.
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)


async def broadcast_build_update(build_id: int, repository: str, status: str, failure_probability: float | None = None) -> None:
    await manager.broadcast({
        "type": "build_update",
        "build_id": build_id,
        "repository": repository,
        "status": status,
        "failure_probability": failure_probability,
    })
