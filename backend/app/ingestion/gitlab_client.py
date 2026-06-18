"""
ingestion/gitlab_client.py
-----------------------------
Thin wrapper around the GitLab REST API (v4) for fetching pipelines, jobs,
and job traces (GitLab's term for logs). Mirrors github_client.py's shape
so sync_service.py can treat both providers uniformly after normalization.

Auth: needs a GitLab personal/project access token with `read_api` scope,
set as GITLAB_TOKEN.

Docs: https://docs.gitlab.com/ee/api/pipelines.html
"""
from __future__ import annotations

import requests

from app.config import get_settings

settings = get_settings()


class GitLabClient:
    def __init__(self, token: str | None = None, api_base: str | None = None):
        self.token = token or settings.gitlab_token
        self.api_base = api_base or settings.gitlab_api_base
        if not self.token:
            raise ValueError("GITLAB_TOKEN not set -- required to call the GitLab API")

    def _headers(self) -> dict:
        return {"PRIVATE-TOKEN": self.token}

    @staticmethod
    def _encode_project_path(owner: str, repo: str) -> str:
        # GitLab's API expects URL-encoded "namespace/project" as the project id
        return f"{owner}%2F{repo}"

    def list_pipelines(self, owner: str, repo: str, per_page: int = 100, max_runs: int = 100) -> list[dict]:
        project = self._encode_project_path(owner, repo)
        pipelines = []
        page = 1
        while len(pipelines) < max_runs:
            resp = requests.get(
                f"{self.api_base}/projects/{project}/pipelines",
                headers=self._headers(),
                params={"per_page": min(per_page, max_runs - len(pipelines)), "page": page, "order_by": "id", "sort": "desc"},
                timeout=30,
            )
            resp.raise_for_status()
            batch = resp.json()
            if not batch:
                break
            pipelines.extend(batch)
            page += 1
            if len(batch) < per_page:
                break
        return pipelines[:max_runs]

    def get_pipeline_detail(self, owner: str, repo: str, pipeline_id: int) -> dict:
        project = self._encode_project_path(owner, repo)
        resp = requests.get(
            f"{self.api_base}/projects/{project}/pipelines/{pipeline_id}",
            headers=self._headers(),
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()

    def get_pipeline_jobs(self, owner: str, repo: str, pipeline_id: int) -> list[dict]:
        project = self._encode_project_path(owner, repo)
        resp = requests.get(
            f"{self.api_base}/projects/{project}/pipelines/{pipeline_id}/jobs",
            headers=self._headers(),
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()

    def get_job_trace(self, owner: str, repo: str, job_id: int, tail_lines: int = 200) -> str:
        project = self._encode_project_path(owner, repo)
        resp = requests.get(
            f"{self.api_base}/projects/{project}/jobs/{job_id}/trace",
            headers=self._headers(),
            timeout=30,
        )
        resp.raise_for_status()
        lines = resp.text.splitlines()
        return "\n".join(lines[-tail_lines:])

    def get_commit_stats(self, owner: str, repo: str, sha: str) -> dict:
        project = self._encode_project_path(owner, repo)
        resp = requests.get(
            f"{self.api_base}/projects/{project}/repository/commits/{sha}",
            headers=self._headers(),
            params={"stats": True},
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        stats = data.get("stats", {})
        diff_resp = requests.get(
            f"{self.api_base}/projects/{project}/repository/commits/{sha}/diff",
            headers=self._headers(),
            timeout=30,
        )
        files_changed = len(diff_resp.json()) if diff_resp.ok else 0
        return {
            "lines_added": stats.get("additions", 0),
            "lines_removed": stats.get("deletions", 0),
            "files_changed": files_changed,
            "author": data.get("author_name"),
        }

    @staticmethod
    def normalize_pipeline(pipeline: dict) -> dict:
        status_map = {
            "success": "success",
            "failed": "failure",
            "canceled": "cancelled",
            "running": "running",
            "pending": "running",
        }
        started = pipeline.get("created_at")
        finished = pipeline.get("updated_at") if pipeline.get("status") in ("success", "failed", "canceled") else None
        duration = pipeline.get("duration")  # GitLab reports this directly in seconds, unlike GitHub

        return {
            "external_id": str(pipeline["id"]),
            "branch": pipeline.get("ref", "unknown"),
            "commit_sha": pipeline.get("sha", ""),
            "status": status_map.get(pipeline.get("status"), "unknown"),
            "started_at": started,
            "finished_at": finished,
            "duration_seconds": float(duration) if duration is not None else None,
        }
