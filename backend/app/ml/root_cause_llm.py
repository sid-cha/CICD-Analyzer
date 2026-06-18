"""
ml/root_cause_llm.py
-----------------------
Sends a failing build's log excerpt to an LLM for root-cause analysis and
a suggested fix. Provider-agnostic (Anthropic or OpenAI via env config) --
this is genuinely calling out to a real API when ANTHROPIC_API_KEY or
OPENAI_API_KEY is set; there's no mock/simulated response path here, by
design, since a fabricated "root cause" would be actively misleading in a
tool meant to speed up debugging.
"""
from __future__ import annotations

import json

import requests

from app.config import get_settings

SYSTEM_PROMPT = """You are a CI/CD debugging assistant. Given a build's failing log excerpt and \
basic metadata, identify the most likely root cause and suggest a concrete fix. Be specific and \
technical -- reference exact error messages, file names, or commands from the log when possible. \
If the log doesn't contain enough information to be confident, say so explicitly rather than guessing.

Respond ONLY with valid JSON, no markdown formatting, no prose outside the JSON object, matching \
exactly this shape:
{
  "root_cause": "one or two sentence diagnosis",
  "confidence": "high" | "medium" | "low",
  "suggested_fix": "concrete, actionable fix",
  "category": "dependency" | "test_flakiness" | "infrastructure" | "configuration" | "code_defect" | "unknown"
}"""


def _build_user_message(log_excerpt: str, metadata: dict) -> str:
    meta_lines = "\n".join(f"- {k}: {v}" for k, v in metadata.items())
    return f"""Build metadata:
{meta_lines}

Failing log excerpt (last lines of the failing job):
---
{log_excerpt[-4000:]}
---

Diagnose the failure."""


def _call_anthropic(prompt: str, api_key: str, model: str) -> str:
    resp = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": 500,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=60,
    )
    resp.raise_for_status()
    data = resp.json()
    return "".join(block["text"] for block in data["content"] if block["type"] == "text")


def _call_openai(prompt: str, api_key: str, model: str) -> str:
    resp = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model,
            "max_tokens": 500,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
        },
        timeout=60,
    )
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"]


def analyze_failure(log_excerpt: str, metadata: dict | None = None) -> dict:
    """Returns a dict with root_cause/confidence/suggested_fix/category.
    Raises if no LLM provider is configured -- callers should catch this
    and fall back to "root cause analysis unavailable" rather than the
    module silently returning a fabricated diagnosis."""
    settings = get_settings()
    metadata = metadata or {}
    prompt = _build_user_message(log_excerpt, metadata)

    if settings.llm_provider == "anthropic":
        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY not set -- required for root cause analysis with llm_provider=anthropic")
        raw = _call_anthropic(prompt, settings.anthropic_api_key, settings.llm_model)
    elif settings.llm_provider == "openai":
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY not set -- required for root cause analysis with llm_provider=openai")
        raw = _call_openai(prompt, settings.openai_api_key, settings.llm_model)
    else:
        raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider}")

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Models occasionally wrap JSON in a code fence despite instructions --
        # one targeted recovery attempt before giving up and surfacing the raw text.
        cleaned = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            return {
                "root_cause": "Could not parse model response as JSON.",
                "confidence": "low",
                "suggested_fix": "Inspect the log manually.",
                "category": "unknown",
                "raw_response": raw,
            }
