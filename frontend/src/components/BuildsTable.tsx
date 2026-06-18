import type { Build } from "../types";

interface Props {
  builds: Build[];
  selectedBuildId: number | null;
  onSelect: (build: Build) => void;
}

export function BuildsTable({ builds, selectedBuildId, onSelect }: Props) {
  if (builds.length === 0) {
    return <p className="empty-state">No builds synced yet for this repository.</p>;
  }

  return (
    <table>
      <thead>
        <tr>
          <th>Status</th>
          <th>Branch</th>
          <th>Commit</th>
          <th>Author</th>
          <th>Started</th>
        </tr>
      </thead>
      <tbody>
        {builds.map((build) => (
          <tr
            key={build.id}
            className="clickable-row"
            style={selectedBuildId === build.id ? { background: "var(--surface-raised)" } : undefined}
            onClick={() => onSelect(build)}
          >
            <td>
              <span className={`status-badge ${build.status}`}>{build.status}</span>
            </td>
            <td className="mono">{build.branch}</td>
            <td className="mono">{build.commit_sha.slice(0, 8)}</td>
            <td>{build.author ?? "\u2014"}</td>
            <td>{build.started_at ? new Date(build.started_at).toLocaleString() : "\u2014"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
