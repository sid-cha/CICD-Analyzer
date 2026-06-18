"""
features/feature_engineering.py
----------------------------------
Turns raw build + commit metadata into the engineered features the
failure predictor trains on. Two entry points:

  - compute_and_store_features(db, build, commit_stats): called during sync,
    writes a BuildFeature row for one build using DB state as of right now.
  - build_feature_frame(db, repository_id): pulls every build+feature for a
    repo into a pandas DataFrame for training (ml/train.py uses this).

Rolling stats (author/branch recent failure rate, consecutive prior
failures) are computed by looking at builds chronologically before the one
in question -- never including future information, which would leak the
label into the features and make the model look better than it actually is.
"""
from __future__ import annotations

from datetime import datetime

import pandas as pd
from sqlalchemy.orm import Session

from app.db.models import Build, BuildFeature, BuildStatus
from app.features.feature_schema import FEATURE_COLUMNS


def _rolling_failure_rate(db: Session, repository_id: int, field: str, value: str, before: datetime, window: int = 10) -> float:
    """Failure rate over the last `window` completed builds matching
    `field == value` (author or branch) that finished strictly before
    `before`. Returns 0.0 if there's no history yet (cold start)."""
    query = (
        db.query(Build)
        .filter(Build.repository_id == repository_id)
        .filter(getattr(Build, field) == value)
        .filter(Build.finished_at.isnot(None))
        .filter(Build.finished_at < before)
        .filter(Build.status.in_([BuildStatus.success, BuildStatus.failure]))
        .order_by(Build.finished_at.desc())
        .limit(window)
    )
    recent = query.all()
    if not recent:
        return 0.0
    failures = sum(1 for b in recent if b.status == BuildStatus.failure)
    return failures / len(recent)


def _consecutive_prior_failures(db: Session, repository_id: int, branch: str, before: datetime) -> int:
    """Counts how many of the most recent builds on this branch, immediately
    preceding `before`, failed back-to-back -- a build right after 3
    failures in a row on the same branch is a meaningfully different risk
    profile than one after a clean streak."""
    recent = (
        db.query(Build)
        .filter(Build.repository_id == repository_id, Build.branch == branch)
        .filter(Build.finished_at.isnot(None), Build.finished_at < before)
        .filter(Build.status.in_([BuildStatus.success, BuildStatus.failure]))
        .order_by(Build.finished_at.desc())
        .limit(20)
        .all()
    )
    streak = 0
    for b in recent:
        if b.status == BuildStatus.failure:
            streak += 1
        else:
            break
    return streak


def compute_and_store_features(db: Session, build: Build, commit_stats: dict) -> BuildFeature:
    reference_time = build.started_at or datetime.utcnow()

    author_rate = (
        _rolling_failure_rate(db, build.repository_id, "author", build.author, reference_time)
        if build.author else 0.0
    )
    branch_rate = _rolling_failure_rate(db, build.repository_id, "branch", build.branch, reference_time)
    streak = _consecutive_prior_failures(db, build.repository_id, build.branch, reference_time)

    feature = db.query(BuildFeature).filter_by(build_id=build.id).one_or_none()
    if feature is None:
        feature = BuildFeature(build_id=build.id)
        db.add(feature)

    feature.commit_diff_lines_added = commit_stats.get("lines_added", 0)
    feature.commit_diff_lines_removed = commit_stats.get("lines_removed", 0)
    feature.files_changed = commit_stats.get("files_changed", 0)
    feature.test_count = _estimate_test_count(build.raw_log_excerpt)
    feature.hour_of_day = reference_time.hour
    feature.day_of_week = reference_time.weekday()
    feature.is_weekend = reference_time.weekday() >= 5
    feature.author_recent_failure_rate = author_rate
    feature.branch_recent_failure_rate = branch_rate
    feature.consecutive_prior_failures = streak
    feature.is_main_branch = build.branch in ("main", "master")
    feature.failed = (
        True if build.status == BuildStatus.failure
        else False if build.status == BuildStatus.success
        else None
    )

    db.commit()
    db.refresh(feature)
    return feature


def _estimate_test_count(log_excerpt: str | None) -> int:
    """Crude but real heuristic: count lines that look like a test-runner
    pass/fail report (e.g. 'PASSED', 'FAILED', 'ok', pytest's '.'/'F'
    dot-output isn't reliably parseable so we look for the summary line
    patterns most CI frameworks emit instead). Replace with a proper
    per-framework parser if you need this to be precise."""
    if not log_excerpt:
        return 0
    count = 0
    for line in log_excerpt.splitlines():
        lowered = line.lower()
        if any(token in lowered for token in (" passed", " failed", "test_", "::test")):
            count += 1
    return count


def build_feature_frame(db: Session, repository_id: int | None = None) -> pd.DataFrame:
    """Pulls every labeled (failed is not null) build+feature row into a
    DataFrame ready for ml/train.py. Filtering to repository_id is optional
    -- omit it to train a cross-repo model if you're tracking several repos
    with similar enough characteristics."""
    query = db.query(BuildFeature).join(Build).filter(BuildFeature.failed.isnot(None))
    if repository_id is not None:
        query = query.filter(Build.repository_id == repository_id)

    rows = []
    for feature in query.all():
        row = {col: getattr(feature, col) for col in FEATURE_COLUMNS}
        row["failed"] = feature.failed
        row["build_id"] = feature.build_id
        rows.append(row)

    return pd.DataFrame(rows)
