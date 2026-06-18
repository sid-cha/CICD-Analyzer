"""
tasks/celery_app.py
----------------------
Celery app + periodic schedule. Run with:
    celery -A app.tasks.celery_app worker --loglevel=info
    celery -A app.tasks.celery_app beat --loglevel=info   # separate process, drives the schedule below

Redis (REDIS_URL) is both the broker and result backend -- one less moving
piece than RabbitMQ + a separate result store for a project this size.
"""
from celery import Celery
from celery.schedules import schedule

from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "cicd_analyzer",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.tasks.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
)

celery_app.conf.beat_schedule = {
    "poll-all-repositories": {
        "task": "app.tasks.tasks.poll_all_repositories",
        "schedule": schedule(run_every=settings.poll_interval_seconds),
    },
    "recluster-failures": {
        "task": "app.tasks.tasks.recluster_all_failures",
        "schedule": schedule(run_every=settings.poll_interval_seconds * 4),  # less frequent -- clustering is heavier
    },
}
