import type { Build } from "../types";

interface Props {
  build: Build | null;
}

function formatDuration(seconds: number | null): string {
  if (seconds == null) return "\u2014";
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

export function BuildDetail({ build }: Props) {
  if (!build) {
    return (
      <div className="panel">
        <h2>Build detail</h2>
        <p className="empty-state">Select a build from the table to see its detail.</p>
      </div>
    );
  }

  return (
    <div className="panel">
      <h2>Build detail</h2>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 16 }}>
        <div>
          <span className={`status-badge ${build.status}`}>{build.status}</span>
          <span className="mono" style={{ marginLeft: 10, fontSize: 13, color: "var(--text-muted)" }}>
            {build.branch} @ {build.commit_sha.slice(0, 8)}
          </span>
        </div>
        <span style={{ fontSize: 12, color: "var(--text-faint)" }}>{formatDuration(build.duration_seconds)}</span>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginBottom: 16, fontSize: 12 }}>
        <div>
          <div style={{ color: "var(--text-faint)" }}>Author</div>
          <div>{build.author ?? "unknown"}</div>
        </div>
        <div>
          <div style={{ color: "var(--text-faint)" }}>Started</div>
          <div>{build.started_at ? new Date(build.started_at).toLocaleString() : "\u2014"}</div>
        </div>
        {build.feature && (
          <>
            <div>
              <div style={{ color: "var(--text-faint)" }}>Diff size</div>
              <div>
                +{build.feature.commit_diff_lines_added} / -{build.feature.commit_diff_lines_removed} ({build.feature.files_changed} files)
              </div>
            </div>
            <div>
              <div style={{ color: "var(--text-faint)" }}>Prior failure streak</div>
              <div>{build.feature.consecutive_prior_failures}</div>
            </div>
          </>
        )}
      </div>

      {build.root_cause_summary && (
        <div style={{ marginBottom: 16 }}>
          <div style={{ color: "var(--text-faint)", fontSize: 12, marginBottom: 4 }}>Root cause (LLM analysis)</div>
          <div style={{ fontSize: 13 }}>{build.root_cause_summary}</div>
        </div>
      )}

      {build.status === "failure" && build.raw_log_excerpt && (
        <div>
          <div style={{ color: "var(--text-faint)", fontSize: 12, marginBottom: 4 }}>Failing job log (tail)</div>
          <div className="log-excerpt">{build.raw_log_excerpt}</div>
        </div>
      )}
    </div>
  );
}
