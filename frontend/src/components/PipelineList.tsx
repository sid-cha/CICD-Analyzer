import type { Build, Repository } from "../types";

interface Props {
  repositories: Repository[];
  selectedId: number | null;
  onSelect: (id: number) => void;
  recentBuildsByRepo: Record<number, Build[]>;
}

const STATUS_COLOR: Record<string, string> = {
  success: "var(--status-success)",
  failure: "var(--status-failure)",
  running: "var(--status-running)",
  cancelled: "var(--status-unknown)",
  unknown: "var(--status-unknown)",
};

/** The pulse strip is the signature element: a sparkline of the last ~20
 * build outcomes for a repo, read left-to-right oldest-to-newest. It's
 * not decorative -- a glance tells you "this repo has been flaky lately"
 * before you click into anything. */
function PulseStrip({ builds }: { builds: Build[] }) {
  const recent = builds.slice(0, 20).reverse();
  if (recent.length === 0) return null;

  return (
    <div className="pulse-strip" title={`${recent.length} most recent builds`}>
      {recent.map((b) => (
        <div
          key={b.id}
          className="pulse-tick"
          style={{
            height: b.status === "failure" ? "100%" : "60%",
            background: STATUS_COLOR[b.status] ?? STATUS_COLOR.unknown,
          }}
        />
      ))}
    </div>
  );
}

export function PipelineList({ repositories, selectedId, onSelect, recentBuildsByRepo }: Props) {
  if (repositories.length === 0) {
    return <p className="empty-state">No repositories tracked yet. Add one to get started.</p>;
  }

  return (
    <nav>
      {repositories.map((repo) => (
        <a
          key={repo.id}
          className={`repo-list-item${selectedId === repo.id ? " active" : ""}`}
          href="#"
          onClick={(e) => {
            e.preventDefault();
            onSelect(repo.id);
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
            <span className="mono" style={{ fontSize: 13 }}>
              {repo.full_name}
            </span>
            <span style={{ fontSize: 11, color: "var(--text-faint)" }}>{repo.provider}</span>
          </div>
          <PulseStrip builds={recentBuildsByRepo[repo.id] ?? []} />
        </a>
      ))}
    </nav>
  );
}
