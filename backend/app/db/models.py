"""
db/models.py
--------------
Core schema:
  Repository  -- a tracked GitHub/GitLab repo
  Build       -- one pipeline run (a GitHub Actions workflow run / GitLab pipeline)
  BuildFeature-- engineered features for that build, used as ML training rows
  Prediction  -- a failure-probability prediction made for a build (pre or post outcome, for calibration tracking)
  ErrorCluster-- a cluster of similar failure log signatures
  LogEntry    -- raw-ish log line/excerpt, linked to a cluster once processed
"""
import enum
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Provider(str, enum.Enum):
    github = "github"
    gitlab = "gitlab"


class BuildStatus(str, enum.Enum):
    success = "success"
    failure = "failure"
    cancelled = "cancelled"
    running = "running"
    unknown = "unknown"


class Repository(Base):
    __tablename__ = "repositories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[Provider] = mapped_column(Enum(Provider), nullable=False)
    owner: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    builds: Mapped[list["Build"]] = relationship(back_populates="repository", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("provider", "owner", "name", name="uq_repo_identity"),)

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"


class Build(Base):
    __tablename__ = "builds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    repository_id: Mapped[int] = mapped_column(ForeignKey("repositories.id"), nullable=False)
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)  # provider's run/pipeline id
    branch: Mapped[str] = mapped_column(String(255), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    author: Mapped[str] = mapped_column(String(255), nullable=True)
    status: Mapped[BuildStatus] = mapped_column(Enum(BuildStatus), default=BuildStatus.unknown)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_log_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)  # tail of failing job log, if any
    root_cause_summary: Mapped[str | None] = mapped_column(Text, nullable=True)  # filled in by LLM analysis

    repository: Mapped["Repository"] = relationship(back_populates="builds")
    feature: Mapped["BuildFeature"] = relationship(back_populates="build", uselist=False, cascade="all, delete-orphan")
    predictions: Mapped[list["Prediction"]] = relationship(back_populates="build", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("repository_id", "external_id", name="uq_build_identity"),)


class BuildFeature(Base):
    """Engineered features for one build -- one row per build, used directly
    as a training/inference row for the failure predictor."""
    __tablename__ = "build_features"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id"), nullable=False, unique=True)

    commit_diff_lines_added: Mapped[int] = mapped_column(Integer, default=0)
    commit_diff_lines_removed: Mapped[int] = mapped_column(Integer, default=0)
    files_changed: Mapped[int] = mapped_column(Integer, default=0)
    test_count: Mapped[int] = mapped_column(Integer, default=0)
    hour_of_day: Mapped[int] = mapped_column(Integer, default=0)        # 0-23
    day_of_week: Mapped[int] = mapped_column(Integer, default=0)        # 0=Monday
    is_weekend: Mapped[bool] = mapped_column(Boolean, default=False)
    author_recent_failure_rate: Mapped[float] = mapped_column(Float, default=0.0)  # rolling failure rate for this author
    branch_recent_failure_rate: Mapped[float] = mapped_column(Float, default=0.0)
    consecutive_prior_failures: Mapped[int] = mapped_column(Integer, default=0)  # streak on this branch right before this build
    is_main_branch: Mapped[bool] = mapped_column(Boolean, default=False)

    # Label, only known after the fact -- null while a build is still running
    failed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    build: Mapped["Build"] = relationship(back_populates="feature")


class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id"), nullable=False)
    failure_probability: Mapped[float] = mapped_column(Float, nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    predicted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    actual_outcome: Mapped[bool | None] = mapped_column(Boolean, nullable=True)  # filled in once the build finishes, for calibration tracking

    build: Mapped["Build"] = relationship(back_populates="predictions")


class ErrorCluster(Base):
    """A group of failures whose log signatures are similar -- e.g.
    'flaky network timeout in integration tests' vs 'dependency version
    conflict in package install'."""
    __tablename__ = "error_clusters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    label: Mapped[str] = mapped_column(String(255), nullable=False)         # short human-readable name, can be auto-generated or edited
    representative_log_excerpt: Mapped[str] = mapped_column(Text, nullable=True)
    occurrence_count: Mapped[int] = mapped_column(Integer, default=0)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    suggested_fix: Mapped[str | None] = mapped_column(Text, nullable=True)  # LLM-suggested or human-curated fix

    log_entries: Mapped[list["LogEntry"]] = relationship(back_populates="cluster")


class LogEntry(Base):
    __tablename__ = "log_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id"), nullable=False)
    cluster_id: Mapped[int | None] = mapped_column(ForeignKey("error_clusters.id"), nullable=True)
    excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # serialized vector, for re-clustering without re-embedding

    cluster: Mapped["ErrorCluster"] = relationship(back_populates="log_entries")
