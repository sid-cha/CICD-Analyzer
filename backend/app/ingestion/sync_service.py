"""
ingestion/sync_service.py
----------------------------
Orchestrates a full sync for one repository: fetch runs from the
provider, normalize them, upsert into the DB, fetch commit stats and
failing-job logs for new/changed builds, and trigger feature engineering.

This is the function both the REST endpoint (POST /sync) and the Celery
periodic task (tasks/tasks.py) call -- keeping the actual sync logic in
one place instead of duplicating it between "do it now" and "do it on a
schedule" code paths.
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models import Build, BuildStatus, Provider, Repository
from app.ingestion.github_client import GitHubClient
from app.ingestion.gitlab_client import GitLabClient

logger = logging.getLogger(__name__)


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def get_or_create_repository(db: Session, provider: str, owner: str, name: str) -> Repository:
    repo = (
        db.query(Repository)
        .filter_by(provider=Provider(provider), owner=owner, name=name)
        .one_or_none()
    )
    if repo is None:
        repo = Repository(provider=Provider(provider), owner=owner, name=name)
        db.add(repo)
        db.commit()
        db.refresh(repo)
    return repo


def sync_repository(db: Session, repository: Repository, max_runs: int = 100) -> dict:
    if repository.provider == Provider.github:
        ingested, updated = _sync_github(db, repository, max_runs)
    else:
        ingested, updated = _sync_gitlab(db, repository, max_runs)

    repository.last_synced_at = datetime.utcnow()
    db.commit()
    return {"repository": repository.full_name, "builds_ingested": ingested, "builds_updated": updated}


def _upsert_build(db: Session, repository: Repository, normalized: dict) -> tuple[Build, bool]:
    """Returns (build, is_new)."""
    build = (
        db.query(Build)
        .filter_by(repository_id=repository.id, external_id=normalized["external_id"])
        .one_or_none()
    )
    is_new = build is None
    if build is None:
        build = Build(repository_id=repository.id, external_id=normalized["external_id"])
        db.add(build)

    build.branch = normalized["branch"]
    build.commit_sha = normalized["commit_sha"]
    build.status = BuildStatus(normalized["status"])
    build.started_at = _parse_dt(normalized["started_at"])
    build.finished_at = _parse_dt(normalized["finished_at"])
    build.duration_seconds = normalized["duration_seconds"]
    db.commit()
    db.refresh(build)
    return build, is_new


def _sync_github(db: Session, repository: Repository, max_runs: int) -> tuple[int, int]:
    client = GitHubClient()
    runs = client.list_workflow_runs(repository.owner, repository.name, max_runs=max_runs)

    ingested = updated = 0
    for run in runs:
        normalized = client.normalize_run(run)
        build, is_new = _upsert_build(db, repository, normalized)
        ingested += int(is_new)
        updated += int(not is_new)

        try:
            commit_stats = client.get_commit_stats(repository.owner, repository.name, build.commit_sha)
            build.author = commit_stats.get("author")
        except Exception as e:  # noqa: BLE001 -- a single bad commit lookup shouldn't kill the whole sync
            logger.warning("Could not fetch commit stats for %s: %s", build.commit_sha, e)
            commit_stats = {}

        if build.status == BuildStatus.failure and not build.raw_log_excerpt:
            try:
                jobs = client.get_run_jobs(repository.owner, repository.name, int(build.external_id))
                failing_job = next((j for j in jobs if j.get("conclusion") == "failure"), None)
                if failing_job:
                    build.raw_log_excerpt = client.get_job_log(repository.owner, repository.name, failing_job["id"])
            except Exception as e:  # noqa: BLE001
                logger.warning("Could not fetch failing job log for run %s: %s", build.external_id, e)

        db.commit()
        _attach_features(db, build, commit_stats)

    return ingested, updated


def _sync_gitlab(db: Session, repository: Repository, max_runs: int) -> tuple[int, int]:
    client = GitLabClient()
    pipelines = client.list_pipelines(repository.owner, repository.name, max_runs=max_runs)

    ingested = updated = 0
    for pipeline in pipelines:
        normalized = client.normalize_pipeline(pipeline)
        build, is_new = _upsert_build(db, repository, normalized)
        ingested += int(is_new)
        updated += int(not is_new)

        try:
            commit_stats = client.get_commit_stats(repository.owner, repository.name, build.commit_sha)
            build.author = commit_stats.get("author")
        except Exception as e:  # noqa: BLE001
            logger.warning("Could not fetch commit stats for %s: %s", build.commit_sha, e)
            commit_stats = {}

        if build.status == BuildStatus.failure and not build.raw_log_excerpt:
            try:
                jobs = client.get_pipeline_jobs(repository.owner, repository.name, int(build.external_id))
                failing_job = next((j for j in jobs if j.get("status") == "failed"), None)
                if failing_job:
                    build.raw_log_excerpt = client.get_job_trace(repository.owner, repository.name, failing_job["id"])
            except Exception as e:  # noqa: BLE001
                logger.warning("Could not fetch failing job trace for pipeline %s: %s", build.external_id, e)

        db.commit()
        _attach_features(db, build, commit_stats)

    return ingested, updated


def _attach_features(db: Session, build: Build, commit_stats: dict) -> None:
    """Delegates to features/feature_engineering.py -- kept as a thin
    wrapper here so sync_service.py doesn't need to know the feature schema."""
    from app.features.feature_engineering import compute_and_store_features
    compute_and_store_features(db, build, commit_stats)
