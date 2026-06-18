"""
api/routes_clusters.py
-------------------------
Read access to error clusters, plus a trigger to re-run clustering over
unclustered failing builds (called after a sync, or on a schedule via
Celery -- see tasks/tasks.py).
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db.models import ErrorCluster
from app.schemas import ErrorClusterOut

router = APIRouter(tags=["clusters"])


@router.get("/clusters", response_model=list[ErrorClusterOut])
def list_clusters(db: Session = Depends(get_db)):
    return db.query(ErrorCluster).order_by(ErrorCluster.occurrence_count.desc()).all()


@router.post("/clusters/recompute")
def recompute_clusters(repository_id: int | None = None, db: Session = Depends(get_db)):
    from app.ml.clustering_service import recluster_failures
    result = recluster_failures(db, repository_id=repository_id)
    return result
