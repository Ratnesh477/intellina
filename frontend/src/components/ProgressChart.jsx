// Minimal inline SVG line chart — no charting library dependency needed for
// a handful of points per topic.
export default function ProgressChart({ series }) {
  const width = 280;
  const height = 100;
  const padding = 10;

  if (series.length === 0) return null;

  const maxAttempt = Math.max(...series.map((s) => s.attempt));
  const minAttempt = Math.min(...series.map((s) => s.attempt));
  const attemptRange = Math.max(maxAttempt - minAttempt, 1);

  const points = series.map((s) => {
    const x = padding + ((s.attempt - minAttempt) / attemptRange) * (width - 2 * padding);
    const y = height - padding - (s.accuracy_pct / 100) * (height - 2 * padding);
    return { x, y, ...s };
  });

  const pathD = points.map((p, i) => `${i === 0 ? "M" : "L"}${p.x},${p.y}`).join(" ");

  return (
    <svg width={width} height={height} className="overflow-visible">
      <line x1={padding} y1={height - padding} x2={width - padding} y2={height - padding} stroke="#e2e8f0" />
      <path d={pathD} fill="none" stroke="#6366f1" strokeWidth={2} />
      {points.map((p, i) => (
        <g key={i}>
          <circle cx={p.x} cy={p.y} r={3} fill="#6366f1" />
          <text x={p.x} y={p.y - 8} fontSize={10} textAnchor="middle" fill="#475569">
            {p.accuracy_pct}%
          </text>
        </g>
      ))}
    </svg>
  );
}
