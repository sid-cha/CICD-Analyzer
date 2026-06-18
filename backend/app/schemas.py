"""
schemas.py
------------
Pydantic v2 schemas for API request/response bodies. Kept separate from
the SQLAlchemy models (db/models.py) deliberately -- the API shape and the
storage shape are allowed to drift independently as the project grows.
"""
from datetime import datetime

from pydantic import BaseModel, Field


class RepositoryCreate(BaseModel):
    provider: str = Field(description="'github' or 'gitlab'")
    owner: str
    name: str


class RepositoryOut(BaseModel):
    id: int
    provider: str
    owner: str
    name: str
    full_name: str
    last_synced_at: datetime | None

    model_config = {"from_attributes": True}


class BuildFeatureOut(BaseModel):
    commit_diff_lines_added: int
    commit_diff_lines_removed: int
    files_changed: int
    test_count: int
    hour_of_day: int
    day_of_week: int
    is_weekend: bool
    author_recent_failure_rate: float
    branch_recent_failure_rate: float
    consecutive_prior_failures: int
    is_main_branch: bool

    model_config = {"from_attributes": True}


class BuildOut(BaseModel):
    id: int
    external_id: str
    branch: str
    commit_sha: str
    author: str | None
    status: str
    started_at: datetime | None
    finished_at: datetime | None
    duration_seconds: float | None
    root_cause_summary: str | None
    raw_log_excerpt: str | None
    feature: BuildFeatureOut | None = None

    model_config = {"from_attributes": True}


class PredictionRequest(BaseModel):
    """Predict failure probability for a hypothetical/in-flight build,
    given its engineered features directly (used by the CI pipeline itself
    to get a pre-merge risk score before running the full suite)."""
    commit_diff_lines_added: int = 0
    commit_diff_lines_removed: int = 0
    files_changed: int = 0
    test_count: int = 0
    hour_of_day: int = Field(ge=0, le=23, default=12)
    day_of_week: int = Field(ge=0, le=6, default=0)
    is_weekend: bool = False
    author_recent_failure_rate: float = 0.0
    branch_recent_failure_rate: float = 0.0
    consecutive_prior_failures: int = 0
    is_main_branch: bool = False


class PredictionOut(BaseModel):
    failure_probability: float
    model_version: str
    top_risk_factors: list[dict]


class ErrorClusterOut(BaseModel):
    id: int
    label: str
    representative_log_excerpt: str | None
    occurrence_count: int
    first_seen_at: datetime
    last_seen_at: datetime
    suggested_fix: str | None

    model_config = {"from_attributes": True}


class SyncRequest(BaseModel):
    max_runs: int = Field(default=100, le=1000)


class SyncResult(BaseModel):
    repository: str
    builds_ingested: int
    builds_updated: int
