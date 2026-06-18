export type BuildStatus = "success" | "failure" | "cancelled" | "running" | "unknown";

export interface Repository {
  id: number;
  provider: string;
  owner: string;
  name: string;
  full_name: string;
  last_synced_at: string | null;
}

export interface BuildFeature {
  commit_diff_lines_added: number;
  commit_diff_lines_removed: number;
  files_changed: number;
  test_count: number;
  hour_of_day: number;
  day_of_week: number;
  is_weekend: boolean;
  author_recent_failure_rate: number;
  branch_recent_failure_rate: number;
  consecutive_prior_failures: number;
  is_main_branch: boolean;
}

export interface Build {
  id: number;
  external_id: string;
  branch: string;
  commit_sha: string;
  author: string | null;
  status: BuildStatus;
  started_at: string | null;
  finished_at: string | null;
  duration_seconds: number | null;
  root_cause_summary: string | null;
  raw_log_excerpt: string | null;
  feature: BuildFeature | null;
}

export interface RiskFactor {
  feature: string;
  value: number;
  importance: number;
}

export interface PredictionResult {
  failure_probability: number;
  model_version: string;
  top_risk_factors: RiskFactor[];
}

export interface ErrorCluster {
  id: number;
  label: string;
  representative_log_excerpt: string | null;
  occurrence_count: number;
  first_seen_at: string;
  last_seen_at: string;
  suggested_fix: string | null;
}

export interface PipelineUpdateMessage {
  type: "build_update" | "sync_complete";
  [key: string]: unknown;
}
