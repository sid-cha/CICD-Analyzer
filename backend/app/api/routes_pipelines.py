"""
api/routes_pipelines.py
--------------------------
CRUD-ish endpoints for tracked repositories and their builds, plus the
sync trigger that kicks off ingestion from GitHub/GitLab.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db.models import Build, Repository
from app.ingestion.sync_service import get_or_create_repository, sync_repository
from app.schemas import BuildOut, RepositoryCreate, RepositoryOut, SyncRequest, SyncResult

router = APIRouter(tags=["pipelines"])


@router.post("/repositories", response_model=RepositoryOut)
def add_repository(payload: RepositoryCreate, db: Session = Depends(get_db)):
    if payload.provider not in ("github", "gitlab"):
        raise HTTPException(status_code=400, detail="provider must be 'github' or 'gitlab'")
    repo = get_or_create_repository(db, payload.provider, payload.owner, payload.name)
    return repo


@router.get("/repositories", response_model=list[RepositoryOut])
def list_repositories(db: Session = Depends(get_db)):
    return db.query(Repository).all()


@router.post("/repositories/{repository_id}/sync", response_model=SyncResult)
def sync_now(repository_id: int, payload: SyncRequest, db: Session = Depends(get_db)):
    repo = db.query(Repository).get(repository_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found")
    try:
        result = sync_repository(db, repo, max_runs=payload.max_runs)
    except ValueError as e:
        # missing token, bad credentials, etc. -- surface clearly rather than a generic 500
        raise HTTPException(status_code=400, detail=str(e))
    return result


@router.get("/repositories/{repository_id}/builds", response_model=list[BuildOut])
def list_builds(repository_id: int, status: str | None = None, limit: int = 100, db: Session = Depends(get_db)):
    query = db.query(Build).filter(Build.repository_id == repository_id)
    if status:
        query = query.filter(Build.status == status)
    return query.order_by(Build.started_at.desc()).limit(limit).all()


@router.get("/builds/{build_id}", response_model=BuildOut)
def get_build(build_id: int, db: Session = Depends(get_db)):
    build = db.query(Build).get(build_id)
    if build is None:
        raise HTTPException(status_code=404, detail="Build not found")
    return build
