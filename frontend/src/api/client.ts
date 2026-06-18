import type { Build, ErrorCluster, PredictionResult, Repository } from "../types";

const BASE_URL = "/api";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${detail}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  listRepositories: () => request<Repository[]>("/repositories"),

  addRepository: (provider: string, owner: string, name: string) =>
    request<Repository>("/repositories", {
      method: "POST",
      body: JSON.stringify({ provider, owner, name }),
    }),

  syncRepository: (repositoryId: number, maxRuns = 100) =>
    request<{ repository: string; builds_ingested: number; builds_updated: number }>(
      `/repositories/${repositoryId}/sync`,
      { method: "POST", body: JSON.stringify({ max_runs: maxRuns }) }
    ),

  listBuilds: (repositoryId: number, status?: string) =>
    request<Build[]>(`/repositories/${repositoryId}/builds${status ? `?status=${status}` : ""}`),

  getBuild: (buildId: number) => request<Build>(`/builds/${buildId}`),

  predict: (features: Record<string, number | boolean>) =>
    request<PredictionResult>("/predict", { method: "POST", body: JSON.stringify(features) }),

  listClusters: () => request<ErrorCluster[]>("/clusters"),

  recomputeClusters: (repositoryId?: number) =>
    request<{ builds_processed: number; clusters_created: number; clusters_updated: number }>(
      `/clusters/recompute${repositoryId ? `?repository_id=${repositoryId}` : ""}`,
      { method: "POST" }
    ),
};
