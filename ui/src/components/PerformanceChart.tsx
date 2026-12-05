import React, { useMemo } from "react";

export interface PerformanceChartProps {
  /** Events per hour, index 0 = 23h ago … index 23 = current hour. */
  hourly: number[];
}

/**
 * Lightweight inline-SVG bar chart of events per hour over the last 24h.
 * No chart dependency: bars are plain <rect> elements on a fixed 24-column
 * grid, with an axis line and hour tick labels every 6h.
 */
export const PerformanceChart: React.FC<PerformanceChartProps> = ({ hourly }) => {
  const { bars, peak } = useMemo(() => {
    const peak = Math.max(1, ...hourly);
    return { peak, bars: hourly };
  }, [hourly]);

  const W = 560;
  const H = 160;
  const PAD = 6;
  const GAP = 4;
  const slotWidth = (W - PAD * 2) / 24;
  const barWidth = Math.max(4, slotWidth - GAP);
  const baseline = H - 22;
  const plotHeight = baseline - PAD;

  return (
    <figure className="obs-performance" aria-label="Events per hour, last 24 hours">
      <svg
        className="obs-performance-svg"
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        preserveAspectRatio="none"
      >
        {/* baseline axis */}
        <line
          x1={PAD}
          x2={W - PAD}
          y1={baseline}
          y2={baseline}
          stroke="rgba(167,139,250,0.35)"
          strokeWidth="1"
        />
        {bars.map((count, i) => {
          const x = PAD + i * slotWidth;
          const height = Math.round((count / peak) * plotHeight);
          const y = baseline - height;
          return (
            <rect
              key={i}
              x={x}
              y={count > 0 ? y : baseline - 2}
              width={barWidth}
              height={count > 0 ? Math.max(2, height) : 2}
              rx="2"
              className="obs-performance-bar"
              data-testid={`obs-perf-bar-${i}`}
              data-count={count}
            />
          );
        })}
        {/* hour ticks every 6h */}
        {[0, 6, 12, 18].map((i) => (
          <text
            key={i}
            x={PAD + i * slotWidth + barWidth / 2}
            y={H - 6}
            textAnchor="middle"
            className="obs-performance-tick"
          >
            {i === 0 ? "-24h" : i === 18 ? "now-6h" : `-${24 - i}h`}
          </text>
        ))}
        <text
          x={W - PAD}
          y={H - 6}
          textAnchor="end"
          className="obs-performance-tick"
        >
          now
        </text>
      </svg>
      <figcaption className="obs-performance-caption">
        {hourly.reduce((s, c) => s + c, 0)} events · peak {peak}/h
      </figcaption>
    </figure>
  );
};

export default PerformanceChart;
