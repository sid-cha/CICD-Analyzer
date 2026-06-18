"""
main.py
---------
FastAPI app entry point.

Run locally:
    uvicorn app.main:app --reload --port 8000

The Redis-to-WebSocket relay (started on app startup) subscribes to the
same "pipeline-updates" channel that Celery tasks publish to (see
tasks/tasks.py::_broadcast_sync_complete), so updates from a background
sync reach any browser tab with the dashboard open, not just requests
handled by this same process.
"""
import asyncio
import json
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import routes_clusters, routes_pipelines, routes_predictions, websocket
from app.config import get_settings
from app.db.base import Base, engine

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
settings = get_settings()

app = FastAPI(
    title="AI-Powered CI/CD Pipeline Analyzer",
    description="Predicts build failures, clusters recurring error patterns, and surfaces LLM-generated root causes.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten this to your actual frontend origin before deploying anywhere real
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_pipelines.router)
app.include_router(routes_predictions.router)
app.include_router(routes_clusters.router)
app.include_router(websocket.router)

_redis_relay_task: asyncio.Task | None = None


@app.on_event("startup")
def on_startup():
    Base.metadata.create_all(bind=engine)
    global _redis_relay_task
    _redis_relay_task = asyncio.create_task(_relay_redis_to_websockets())


@app.on_event("shutdown")
def on_shutdown():
    if _redis_relay_task:
        _redis_relay_task.cancel()


async def _relay_redis_to_websockets():
    """Subscribes to Redis pub/sub and forwards messages to all connected
    WebSocket clients. Runs as a background task for the lifetime of the
    app; failures here are logged, not raised, since a relay outage
    shouldn't take down the REST API."""
    try:
        import redis.asyncio as aioredis
    except ImportError:
        logger.warning("redis package not installed -- real-time relay disabled, REST endpoints still work")
        return

    try:
        r = aioredis.from_url(settings.redis_url)
        pubsub = r.pubsub()
        await pubsub.subscribe("pipeline-updates")
        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            try:
                payload = json.loads(message["data"])
            except (json.JSONDecodeError, TypeError):
                continue
            await websocket.manager.broadcast(payload)
    except Exception as e:  # noqa: BLE001
        logger.warning("Redis relay stopped: %s", e)


@app.get("/health")
def health():
    return {"status": "ok"}
