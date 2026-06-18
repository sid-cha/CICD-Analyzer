"""
ingestion/github_client.py
-----------------------------
Thin wrapper around the GitHub REST API for fetching Actions workflow runs,
their jobs, and failing-job logs. Uses `requests` directly rather than
PyGithub so there's no extra abstraction between you and the actual API
shape -- useful when you're debugging why a field is missing.

Auth: needs a GitHub personal access token (classic or fine-grained) with
`actions:read` and `repo` (for private repos) scope, set as GITHUB_TOKEN.

Docs: https://docs.github.com/en/rest/actions/workflow-runs
"""
from __future__ import annotations

from datetime import datetime

import requests

from app.config import get_settings

settings = get_settings()


class GitHubClient:
    def __init__(self, token: str | None = None, api_base: str | None = None):
        self.token = token or settings.github_token
        self.api_base = api_base or settings.github_api_base
        if not self.token:
            raise ValueError("GITHUB_TOKEN not set -- required to call the GitHub API")

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def list_workflow_runs(self, owner: str, repo: str, per_page: int = 100, max_runs: int = 100) -> list[dict]:
        """Paginates through /repos/{owner}/{repo}/actions/runs until max_runs
        is reached or there are no more pages."""
        runs = []
        page = 1
        while len(runs) < max_runs:
            resp = requests.get(
                f"{self.api_base}/repos/{owner}/{repo}/actions/runs",
                headers=self._headers(),
                params={"per_page": min(per_page, max_runs - len(runs)), "page": page},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            batch = data.get("workflow_runs", [])
            if not batch:
                break
            runs.extend(batch)
            page += 1
            if len(batch) < per_page:
                break
        return runs[:max_runs]

    def get_run_jobs(self, owner: str, repo: str, run_id: int) -> list[dict]:
        resp = requests.get(
            f"{self.api_base}/repos/{owner}/{repo}/actions/runs/{run_id}/jobs",
            headers=self._headers(),
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json().get("jobs", [])

    def get_job_log(self, owner: str, repo: str, job_id: int, tail_lines: int = 200) -> str:
        """GitHub serves job logs as a redirect to a plain-text file (not
        a zip, despite the run-level log endpoint being a zip). Returns the
        last `tail_lines` lines, which is usually where the actual error is."""
        resp = requests.get(
            f"{self.api_base}/repos/{owner}/{repo}/actions/jobs/{job_id}/logs",
            headers=self._headers(),
            timeout=30,
        )
        resp.raise_for_status()
        lines = resp.text.splitlines()
        return "\n".join(lines[-tail_lines:])

    def get_commit_stats(self, owner: str, repo: str, sha: str) -> dict:
        """Returns lines added/removed/files changed for a commit -- used
        directly as engineered features (bigger diffs correlate with higher
        failure risk in most codebases)."""
        resp = requests.get(
            f"{self.api_base}/repos/{owner}/{repo}/commits/{sha}",
            headers=self._headers(),
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        stats = data.get("stats", {})
        return {
            "lines_added": stats.get("additions", 0),
            "lines_removed": stats.get("deletions", 0),
            "files_changed": len(data.get("files", [])),
            "author": (data.get("author") or {}).get("login") or (data.get("commit", {}).get("author") or {}).get("name"),
        }

    @staticmethod
    def normalize_run(run: dict) -> dict:
        """Maps a raw GitHub API run object onto the fields the rest of the
        pipeline expects, regardless of provider."""
        status_map = {
            "completed": {"success": "success", "failure": "failure", "cancelled": "cancelled"}.get(
                run.get("conclusion"), "unknown"
            ),
            "in_progress": "running",
            "queued": "running",
        }
        normalized_status = status_map.get(run.get("status"), "unknown")

        started = run.get("run_started_at")
        finished = run.get("updated_at") if run.get("status") == "completed" else None
        duration = None
        if started and finished:
            duration = (datetime.fromisoformat(finished.replace("Z", "+00:00")) -
                        datetime.fromisoformat(started.replace("Z", "+00:00"))).total_seconds()

        return {
            "external_id": str(run["id"]),
            "branch": run.get("head_branch", "unknown"),
            "commit_sha": run.get("head_sha", ""),
            "status": normalized_status,
            "started_at": started,
            "finished_at": finished,
            "duration_seconds": duration,
        }
