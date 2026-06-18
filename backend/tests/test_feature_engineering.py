"""
tests/test_feature_engineering.py
-------------------------------------
Unlike the ml/ tests, these need a real (if in-memory) database, since
feature_engineering.py's rolling stats query prior builds. Requires
SQLAlchemy installed -- not runnable in environments without it, but
that's exactly the environment these tests are meant to catch problems in
(CI, or your local dev setup) rather than the sandbox this repo was
originally drafted in.
"""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import Build, BuildStatus, Provider, Repository
from app.features.feature_engineering import (
    _consecutive_prior_failures,
    _rolling_failure_rate,
    compute_and_store_features,
)


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture
def repository(db_session):
    repo = Repository(provider=Provider.github, owner="acme", name="widgets")
    db_session.add(repo)
    db_session.commit()
    return repo


def _make_build(db_session, repository, branch, author, status, finished_at):
    build = Build(
        repository_id=repository.id,
        external_id=f"run-{finished_at.timestamp()}-{branch}-{author}",
        branch=branch,
        commit_sha="a" * 40,
        author=author,
        status=status,
        started_at=finished_at - timedelta(minutes=5),
        finished_at=finished_at,
        duration_seconds=300,
    )
    db_session.add(build)
    db_session.commit()
    return build


def test_rolling_failure_rate_cold_start_is_zero(db_session, repository):
    rate = _rolling_failure_rate(db_session, repository.id, "author", "alice", datetime.utcnow())
    assert rate == 0.0


def test_rolling_failure_rate_excludes_future_builds(db_session, repository):
    """Critical correctness property: a build that finished AFTER the
    reference time must never affect the rolling rate -- otherwise the
    model trains on label leakage and looks better than it really is."""
    now = datetime.utcnow()
    _make_build(db_session, repository, "main", "alice", BuildStatus.failure, now + timedelta(hours=1))

    rate = _rolling_failure_rate(db_session, repository.id, "author", "alice", now)
    assert rate == 0.0  # the only build on record is in the future relative to `now`


def test_rolling_failure_rate_computes_correctly(db_session, repository):
    now = datetime.utcnow()
    for i, status in enumerate([BuildStatus.success, BuildStatus.failure, BuildStatus.failure, BuildStatus.success]):
        _make_build(db_session, repository, "main", "alice", status, now - timedelta(hours=4 - i))

    rate = _rolling_failure_rate(db_session, repository.id, "author", "alice", now)
    assert rate == pytest.approx(0.5)  # 2 of 4 prior builds failed


def test_consecutive_prior_failures_counts_streak(db_session, repository):
    now = datetime.utcnow()
    # success, then 3 failures in a row, most recent last
    for i, status in enumerate([BuildStatus.success, BuildStatus.failure, BuildStatus.failure, BuildStatus.failure]):
        _make_build(db_session, repository, "main", "alice", status, now - timedelta(hours=4 - i))

    streak = _consecutive_prior_failures(db_session, repository.id, "main", now)
    assert streak == 3


def test_consecutive_prior_failures_resets_after_success(db_session, repository):
    now = datetime.utcnow()
    for i, status in enumerate([BuildStatus.failure, BuildStatus.failure, BuildStatus.success]):
        _make_build(db_session, repository, "main", "alice", status, now - timedelta(hours=3 - i))

    streak = _consecutive_prior_failures(db_session, repository.id, "main", now)
    assert streak == 0  # most recent build before `now` was a success


def test_compute_and_store_features_writes_expected_row(db_session, repository):
    build = _make_build(db_session, repository, "main", "alice", BuildStatus.failure, datetime.utcnow())
    build.raw_log_excerpt = "FAILED tests/test_x.py::test_y - AssertionError"

    feature = compute_and_store_features(db_session, build, {"lines_added": 120, "lines_removed": 30, "files_changed": 4})

    assert feature.commit_diff_lines_added == 120
    assert feature.files_changed == 4
    assert feature.is_main_branch is True
    assert feature.failed is True
