"""
ml/clustering_service.py
---------------------------
DB-aware orchestration layer for ml/log_clustering.py: pulls failing
builds that have a log excerpt but aren't yet assigned to a cluster,
clusters them, and either attaches them to an existing cluster (by
nearest-centroid match) or creates a new one. Also fills in
root_cause_summary on the build itself using ml/root_cause_llm.py when an
LLM provider is configured.
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models import Build, BuildStatus, ErrorCluster, LogEntry
from app.ml.log_clustering import LogClusterer, extract_error_signature

logger = logging.getLogger(__name__)


def _get_unclustered_failing_builds(db: Session, repository_id: int | None) -> list[Build]:
    query = (
        db.query(Build)
        .filter(Build.status == BuildStatus.failure)
        .filter(Build.raw_log_excerpt.isnot(None))
        .outerjoin(LogEntry, LogEntry.build_id == Build.id)
        .filter(LogEntry.id.is_(None))
    )
    if repository_id is not None:
        query = query.filter(Build.repository_id == repository_id)
    return query.all()


def recluster_failures(db: Session, repository_id: int | None = None, attempt_root_cause: bool = True) -> dict:
    builds = _get_unclustered_failing_builds(db, repository_id)
    if not builds:
        return {"builds_processed": 0, "clusters_created": 0, "clusters_updated": 0}

    signatures = [extract_error_signature(b.raw_log_excerpt) for b in builds]

    clusterer = LogClusterer(embedding_backend="auto")
    result = clusterer.cluster(signatures)

    existing_clusters = db.query(ErrorCluster).all()

    created = updated = 0
    for build, signature, label in zip(builds, signatures, result.labels):
        cluster = _match_or_create_cluster(db, existing_clusters, signature, result.cluster_centers_text.get(int(label), signature))
        if cluster.id is None:
            created += 1
        else:
            updated += 1

        cluster.occurrence_count += 1
        cluster.last_seen_at = datetime.utcnow()
        db.add(cluster)
        db.flush()  # ensure cluster.id is populated before we reference it below

        log_entry = LogEntry(build_id=build.id, cluster_id=cluster.id, excerpt=signature)
        db.add(log_entry)

        if attempt_root_cause and not build.root_cause_summary:
            _try_attach_root_cause(db, build, cluster)

        db.commit()
        if cluster not in existing_clusters:
            existing_clusters.append(cluster)

    return {"builds_processed": len(builds), "clusters_created": created, "clusters_updated": updated}


def _match_or_create_cluster(db: Session, existing: list[ErrorCluster], signature: str, representative_text: str) -> ErrorCluster:
    """Simple substring/overlap heuristic to decide whether this signature
    belongs to an existing cluster from a PREVIOUS clustering run (the
    KMeans labels above are only consistent within a single run -- across
    runs we need some way to recognize 'this is the same error pattern as
    cluster #3 from last week'). A production system would persist cluster
    centroids and compare via cosine distance; this text-overlap check is
    a deliberately simple version of the same idea."""
    signature_tokens = set(signature.lower().split())
    best_match, best_overlap = None, 0.0

    for cluster in existing:
        if not cluster.representative_log_excerpt:
            continue
        cluster_tokens = set(cluster.representative_log_excerpt.lower().split())
        if not cluster_tokens:
            continue
        overlap = len(signature_tokens & cluster_tokens) / max(len(signature_tokens | cluster_tokens), 1)
        if overlap > best_overlap:
            best_match, best_overlap = cluster, overlap

    if best_match and best_overlap > 0.6:
        return best_match

    new_cluster = ErrorCluster(
        label=_auto_label(representative_text),
        representative_log_excerpt=representative_text,
        occurrence_count=0,
    )
    db.add(new_cluster)
    db.flush()
    return new_cluster


def _auto_label(representative_text: str) -> str:
    """Cheap heuristic label from the first error-looking line, until a
    human edits it or an LLM call (see _try_attach_root_cause) overwrites
    it with something better."""
    first_line = representative_text.splitlines()[0] if representative_text else "Unlabeled error"
    return first_line[:80]


def _try_attach_root_cause(db: Session, build: Build, cluster: ErrorCluster) -> None:
    from app.ml.root_cause_llm import analyze_failure

    try:
        analysis = analyze_failure(
            build.raw_log_excerpt or "",
            metadata={"branch": build.branch, "author": build.author or "unknown", "status": build.status.value},
        )
    except RuntimeError as e:
        logger.info("Skipping root cause analysis (no LLM configured): %s", e)
        return
    except Exception as e:  # noqa: BLE001 -- a flaky LLM call shouldn't break the clustering pipeline
        logger.warning("Root cause analysis failed for build %s: %s", build.id, e)
        return

    build.root_cause_summary = analysis.get("root_cause")
    if not cluster.suggested_fix and analysis.get("suggested_fix"):
        cluster.suggested_fix = analysis["suggested_fix"]
    db.add(build)
    db.add(cluster)
