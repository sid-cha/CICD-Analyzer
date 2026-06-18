"""
notifications/slack_notifier.py
----------------------------------
Posts to a Slack Incoming Webhook when a build's predicted failure
probability crosses the configured threshold, or when a build actually
fails. Real HTTP call to whatever SLACK_WEBHOOK_URL points at -- no mock
mode, since a notifier that silently no-ops isn't something you want to
discover during an actual incident.
"""
from __future__ import annotations

import logging

import requests

from app.config import get_settings

logger = logging.getLogger(__name__)


def _post(webhook_url: str, blocks_text: str) -> bool:
    try:
        resp = requests.post(webhook_url, json={"text": blocks_text}, timeout=10)
        resp.raise_for_status()
        return True
    except requests.RequestException as e:
        logger.warning("Slack notification failed: %s", e)
        return False


def notify_high_risk_prediction(repository: str, branch: str, commit_sha: str, probability: float, top_factors: list[dict]) -> bool:
    settings = get_settings()
    if not settings.slack_webhook_url:
        logger.info("SLACK_WEBHOOK_URL not set -- skipping high-risk notification")
        return False
    if probability < settings.failure_probability_alert_threshold:
        return False

    factors_text = ", ".join(f"{f['feature']}={f['value']}" for f in top_factors[:3])
    text = (
        f":rotating_light: *High failure risk predicted* for `{repository}` on branch `{branch}` "
        f"({commit_sha[:8]})\n"
        f"Predicted failure probability: *{probability:.0%}*\n"
        f"Top contributing factors: {factors_text}"
    )
    return _post(settings.slack_webhook_url, text)


def notify_build_failed(repository: str, branch: str, commit_sha: str, root_cause: str | None) -> bool:
    settings = get_settings()
    if not settings.slack_webhook_url:
        return False

    cause_line = f"\nRoot cause: {root_cause}" if root_cause else "\nRoot cause analysis pending."
    text = f":x: Build failed for `{repository}` on branch `{branch}` ({commit_sha[:8]}){cause_line}"
    return _post(settings.slack_webhook_url, text)
