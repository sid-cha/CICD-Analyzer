interface Props {
  probability: number; // 0-1
  modelVersion: string;
}

const SIZE = 120;
const STROKE = 10;
const RADIUS = SIZE / 2 - STROKE;
const CIRCUMFERENCE = Math.PI * RADIUS; // semicircle

function colorForProbability(p: number): string {
  if (p >= 0.7) return "var(--status-failure)";
  if (p >= 0.4) return "var(--status-running)";
  return "var(--status-success)";
}

/** A semicircular gauge rather than a full donut -- reads faster at a
 * glance ("how far toward the danger end is the needle") and leaves room
 * for the percentage label to sit where a speedometer's would. */
export function FailureProbabilityGauge({ probability, modelVersion }: Props) {
  const clamped = Math.min(Math.max(probability, 0), 1);
  const offset = CIRCUMFERENCE * (1 - clamped);
  const color = colorForProbability(clamped);

  return (
    <div className="gauge-wrapper">
      <svg width={SIZE} height={SIZE / 2 + STROKE} viewBox={`0 0 ${SIZE} ${SIZE / 2 + STROKE}`}>
        <path
          d={`M ${STROKE} ${SIZE / 2} A ${RADIUS} ${RADIUS} 0 0 1 ${SIZE - STROKE} ${SIZE / 2}`}
          fill="none"
          stroke="var(--border)"
          strokeWidth={STROKE}
          strokeLinecap="round"
        />
        <path
          d={`M ${STROKE} ${SIZE / 2} A ${RADIUS} ${RADIUS} 0 0 1 ${SIZE - STROKE} ${SIZE / 2}`}
          fill="none"
          stroke={color}
          strokeWidth={STROKE}
          strokeLinecap="round"
          strokeDasharray={CIRCUMFERENCE}
          strokeDashoffset={offset}
          style={{ transition: "stroke-dashoffset 0.4s ease, stroke 0.4s ease" }}
        />
        <text x={SIZE / 2} y={SIZE / 2 - 4} textAnchor="middle" fontSize="22" fontWeight="600" fill={color} fontFamily="var(--font-mono)">
          {Math.round(clamped * 100)}%
        </text>
      </svg>
      <div>
        <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Predicted failure risk</div>
        <div style={{ fontSize: 11, color: "var(--text-faint)" }} className="mono">
          model {modelVersion}
        </div>
      </div>
    </div>
  );
}
