import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "./api/client";
import { useWebSocket } from "./hooks/useWebSocket";
import { PipelineList } from "./components/PipelineList";
import { BuildsTable } from "./components/BuildsTable";
import { BuildDetail } from "./components/BuildDetail";
import { FailureProbabilityGauge } from "./components/FailureProbabilityGauge";
import { FailureTrendChart } from "./components/FailureTrendChart";
import { ErrorClusterChart } from "./components/ErrorClusterChart";
import type { Build, ErrorCluster, PredictionResult, Repository } from "./types";

export default function App() {
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState<number | null>(null);
  const [builds, setBuilds] = useState<Build[]>([]);
  const [recentBuildsByRepo, setRecentBuildsByRepo] = useState<Record<number, Build[]>>({});
  const [selectedBuild, setSelectedBuild] = useState<Build | null>(null);
  const [prediction, setPrediction] = useState<PredictionResult | null>(null);
  const [clusters, setClusters] = useState<ErrorCluster[]>([]);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const { lastMessage, connected } = useWebSocket();

  const loadRepositories = useCallback(async () => {
    try {
      const repos = await api.listRepositories();
      setRepositories(repos);
      for (const repo of repos) {
        api
          .listBuilds(repo.id)
          .then((b) => setRecentBuildsByRepo((prev) => ({ ...prev, [repo.id]: b })))
          .catch(() => undefined);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load repositories");
    }
  }, []);

  useEffect(() => {
    loadRepositories();
    api.listClusters().then(setClusters).catch(() => undefined);
  }, [loadRepositories]);

  useEffect(() => {
    if (selectedRepoId == null) return;
    api
      .listBuilds(selectedRepoId)
      .then(setBuilds)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load builds"));
  }, [selectedRepoId]);

  // Re-fetch the active repo's builds and the cluster list whenever a
  // real-time update arrives, so the dashboard doesn't need polling.
  useEffect(() => {
    if (!lastMessage) return;
    if (selectedRepoId != null) {
      api.listBuilds(selectedRepoId).then(setBuilds).catch(() => undefined);
    }
    api.listClusters().then(setClusters).catch(() => undefined);
  }, [lastMessage, selectedRepoId]);

  const handleSelectBuild = useCallback((build: Build) => {
    setSelectedBuild(build);
    setPrediction(null);
    if (build.feature) {
      api
        .predict({
          commit_diff_lines_added: build.feature.commit_diff_lines_added,
          commit_diff_lines_removed: build.feature.commit_diff_lines_removed,
          files_changed: build.feature.files_changed,
          test_count: build.feature.test_count,
          hour_of_day: build.feature.hour_of_day,
          day_of_week: build.feature.day_of_week,
          is_weekend: build.feature.is_weekend,
          author_recent_failure_rate: build.feature.author_recent_failure_rate,
          branch_recent_failure_rate: build.feature.branch_recent_failure_rate,
          consecutive_prior_failures: build.feature.consecutive_prior_failures,
          is_main_branch: build.feature.is_main_branch,
        })
        .then(setPrediction)
        .catch(() => setPrediction(null)); // no trained model yet -- the gauge just won't render, which is fine
    }
  }, []);

  const handleSync = useCallback(async () => {
    if (selectedRepoId == null) return;
    setSyncing(true);
    setError(null);
    try {
      await api.syncRepository(selectedRepoId);
      const updated = await api.listBuilds(selectedRepoId);
      setBuilds(updated);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sync failed");
    } finally {
      setSyncing(false);
    }
  }, [selectedRepoId]);

  const selectedRepo = useMemo(() => repositories.find((r) => r.id === selectedRepoId) ?? null, [repositories, selectedRepoId]);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar-header">
          <span className="brand-mark">$</span>
          <h1>pipeline-analyzer</h1>
        </div>
        <div style={{ fontSize: 11, color: connected ? "var(--status-success)" : "var(--text-faint)", marginBottom: 16 }}>
          {connected ? "\u25CF live" : "\u25CB connecting\u2026"}
        </div>
        <PipelineList
          repositories={repositories}
          selectedId={selectedRepoId}
          onSelect={(id) => {
            setSelectedRepoId(id);
            setSelectedBuild(null);
            setPrediction(null);
          }}
          recentBuildsByRepo={recentBuildsByRepo}
        />
      </aside>

      <main className="main-content">
        {error && (
          <div className="panel" style={{ borderColor: "var(--status-failure)" }}>
            <span style={{ color: "var(--status-failure)" }}>{error}</span>
          </div>
        )}

        {!selectedRepo ? (
          <div className="panel">
            <p className="empty-state">Select a repository from the sidebar, or add one via the API (POST /repositories).</p>
          </div>
        ) : (
          <>
            <div className="panel" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <div>
                <h2 style={{ marginBottom: 4 }}>{selectedRepo.full_name}</h2>
                <span style={{ fontSize: 12, color: "var(--text-faint)" }}>
                  {selectedRepo.last_synced_at ? `last synced ${new Date(selectedRepo.last_synced_at).toLocaleString()}` : "never synced"}
                </span>
              </div>
              <button onClick={handleSync} disabled={syncing}>
                {syncing ? "Syncing\u2026" : "Sync now"}
              </button>
            </div>

            <div className="panel">
              <h2>Failure rate trend</h2>
              <FailureTrendChart builds={builds} />
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1.3fr 0.7fr", gap: 20 }}>
              <div className="panel">
                <h2>Builds</h2>
                <BuildsTable builds={builds} selectedBuildId={selectedBuild?.id ?? null} onSelect={handleSelectBuild} />
              </div>

              <div>
                {prediction && (
                  <div className="panel">
                    <h2>Risk prediction</h2>
                    <FailureProbabilityGauge probability={prediction.failure_probability} modelVersion={prediction.model_version} />
                    <div style={{ marginTop: 12 }}>
                      {prediction.top_risk_factors.map((f) => (
                        <div className="risk-factor-row" key={f.feature}>
                          <span>{f.feature}</span>
                          <span>{typeof f.value === "number" ? f.value.toFixed(2) : f.value}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
                <BuildDetail build={selectedBuild} />
              </div>
            </div>

            <div className="panel">
              <h2>Recurring error clusters</h2>
              <ErrorClusterChart clusters={clusters} />
            </div>
          </>
        )}
      </main>
    </div>
  );
}
