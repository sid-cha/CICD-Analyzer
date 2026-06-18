"""
tasks/tasks.py
-----------------
Actual task bodies. Each task opens its own DB session (Celery workers are
separate processes from the FastAPI app, so they can't share the
request-scoped `get_db` dependency) and closes it when done.
"""
import logging

from app.db.base import SessionLocal
from app.db.models import Repository
from app.ingestion.sync_service import sync_repository
from app.ml.clustering_service import recluster_failures
from app.notifications.slack_notifier import notify_build_failed
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.tasks.sync_repository_task")
def sync_repository_task(repository_id: int, max_runs: int = 100) -> dict:
    db = SessionLocal()
    try:
        repo = db.query(Repository).get(repository_id)
        if repo is None:
            return {"error": f"Repository {repository_id} not found"}
        result = sync_repository(db, repo, max_runs=max_runs)

        from app.db.models import Build, BuildStatus
        recent_failures = (
            db.query(Build)
            .filter(Build.repository_id == repository_id, Build.status == BuildStatus.failure)
            .order_by(Build.finished_at.desc())
            .limit(5)
            .all()
        )
        for build in recent_failures:
            notify_build_failed(repo.full_name, build.branch, build.commit_sha, build.root_cause_summary)

        _broadcast_sync_complete(repo.full_name, result)
        return result
    finally:
        db.close()


@celery_app.task(name="app.tasks.tasks.poll_all_repositories")
def poll_all_repositories() -> dict:
    """Periodic task (see celery_app.py beat schedule): syncs every
    tracked repository in turn. Failures on one repo (bad token, API
    rate limit) are logged and skipped rather than aborting the whole run."""
    db = SessionLocal()
    try:
        repo_ids = [r.id for r in db.query(Repository).all()]
    finally:
        db.close()

    results = {}
    for repo_id in repo_ids:
        try:
            results[repo_id] = sync_repository_task(repo_id)
        except Exception as e:  # noqa: BLE001
            logger.error("Sync failed for repository %s: %s", repo_id, e)
            results[repo_id] = {"error": str(e)}
    return results


@celery_app.task(name="app.tasks.tasks.recluster_all_failures")
def recluster_all_failures() -> dict:
    db = SessionLocal()
    try:
        return recluster_failures(db, repository_id=None)
    finally:
        db.close()


def _broadcast_sync_complete(repository_name: str, result: dict) -> None:
    """Fires the WebSocket broadcast from within a sync Celery task. The
    websocket manager lives in the FastAPI process, not the worker process
    -- in this single-instance setup we broadcast via Redis pub/sub instead
    of calling the in-process manager directly, so the FastAPI process
    (subscribed to the same channel) can relay it to its connected clients."""
    import json

    import redis

    from app.config import get_settings
    settings = get_settings()
    try:
        r = redis.from_url(settings.redis_url)
        r.publish("pipeline-updates", json.dumps({"type": "sync_complete", "repository": repository_name, **result}))
    except Exception as e:  # noqa: BLE001 -- notification failure shouldn't fail the sync task
        logger.warning("Could not publish sync-complete event to Redis: %s", e)
