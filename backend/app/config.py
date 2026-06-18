"""
config.py
-----------
Central settings, loaded from environment variables (.env in local dev,
real env vars in Docker/production). Nothing here is hardcoded -- every
credential is read at runtime so the repo is safe to make public.
"""
import os
from functools import lru_cache


class Settings:
    # --- Database ---
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./cicd_analyzer.db")

    # --- Redis (Celery broker + real-time pub/sub) ---
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")

    # --- GitHub ---
    github_token: str | None = os.getenv("GITHUB_TOKEN")
    github_api_base: str = os.getenv("GITHUB_API_BASE", "https://api.github.com")

    # --- GitLab ---
    gitlab_token: str | None = os.getenv("GITLAB_TOKEN")
    gitlab_api_base: str = os.getenv("GITLAB_API_BASE", "https://gitlab.com/api/v4")

    # --- LLM for root-cause analysis (provider-agnostic: set whichever you have) ---
    llm_provider: str = os.getenv("LLM_PROVIDER", "anthropic")  # "anthropic" | "openai"
    anthropic_api_key: str | None = os.getenv("ANTHROPIC_API_KEY")
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY")
    llm_model: str = os.getenv("LLM_MODEL", "claude-sonnet-4-6")

    # --- Slack notifications ---
    slack_webhook_url: str | None = os.getenv("SLACK_WEBHOOK_URL")
    failure_probability_alert_threshold: float = float(os.getenv("FAILURE_ALERT_THRESHOLD", "0.7"))

    # --- ML ---
    model_artifact_path: str = os.getenv("MODEL_ARTIFACT_PATH", "artifacts/failure_predictor.joblib")
    min_training_samples: int = int(os.getenv("MIN_TRAINING_SAMPLES", "50"))

    # --- Polling ---
    poll_interval_seconds: int = int(os.getenv("POLL_INTERVAL_SECONDS", "300"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
