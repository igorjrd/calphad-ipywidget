/** SVG line chart. */
import { useState } from "preact/hooks";

export interface Series {
  name: string;
  /** ``null``: there is no value at this temperature. */
  values: (number | null)[];
  color: string;
  dash: string;
}

/** Categorical palette in fixed order (colorblind-safe between neighbors). */
const COLORS = [
  "#257de0",
  "#f47230",
  "#00b894",
  "#f2a600",
  "#ee7fac",
  "#008a17",
  "#6a4ce2",
  "#ec4647",
];
/** Beyond the eight colors, the dash tells apart: color is never the only repeated cue. */
const DASHES = ["", "7 4", "2 3"];

export const seriesStyle = (index: number) => ({
  color: COLORS[index % COLORS.length],
  dash: DASHES[Math.floor(index / COLORS.length) % DASHES.length],
});

const WIDTH = 720;
const HEIGHT = 380;
const MARGIN = { top: 14, right: 18, bottom: 42, left: 58 };
const PLOT_W = WIDTH - MARGIN.left - MARGIN.right;
const PLOT_H = HEIGHT - MARGIN.top - MARGIN.bottom;
const LOG_FLOOR = 1e-4;
const ABSENT = 1e-8;

export function niceTicks(low: number, high: number, count = 7): number[] {
  const raw = (high - low) / count || 1;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = power * [1, 2, 2.5, 5, 10].find((m) => m * power >= raw)!;
  const ticks = [];
  for (let t = Math.ceil(low / step) * step; t <= high + step * 1e-6; t += step) {
    ticks.push(Number(t.toPrecision(12)));
  }
  return ticks;
}

export const formatAmount = (value: number) =>
  value !== 0 && Math.abs(value) < 1e-3 ? value.toExponential(2) : value.toFixed(4);

export function PhaseChart(props: {
  x: number[];
  series: Series[];
  hidden: Set<string>;
  logScale: boolean;
  /** Fits the top of the y axis to the largest visible value. */
  fitY?: boolean;
  /** Also draws the stretches at zero (default: only where the value is positive). */
  keepZeros?: boolean;
  formatX: (value: number) => string;
  xLabel: string;
  yLabel: string;
}) {
  const { x, series, hidden, logScale } = props;
  const [cursor, setCursor] = useState<number | null>(null);

  // Abscissas may come in descending order (cooling).
  const xMin = Math.min(...x);
  const xMax = Math.max(...x) > xMin ? Math.max(...x) : xMin + 1;
  const px = (value: number) => MARGIN.left + ((value - xMin) / (xMax - xMin)) * PLOT_W;
  const visible = series.filter((s) => !hidden.has(s.name));
  let yMax = 1;
  if (props.fitY && !logScale) {
    const top = Math.max(0, ...visible.flatMap((s) => s.values.map((v) => v ?? 0)));
    yMax = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.6, 0.8, 1].find(
      (limit) => top <= limit,
    ) ?? 1;
  }
  const py = (value: number) => {
    const unit = logScale
      ? 1 - Math.log10(Math.max(value, LOG_FLOOR)) / Math.log10(LOG_FLOOR)
      : value / yMax;
    return MARGIN.top + (1 - unit) * PLOT_H;
  };
  const yTicks = logScale ? [1e-4, 1e-3, 1e-2, 1e-1, 1] : niceTicks(0, yMax, 5);
  const floor = logScale ? LOG_FLOOR : ABSENT;

  /** Draws only where there is a value, including the point where an amount reaches zero. */
  const path = (values: (number | null)[]) => {
    const drawable = (i: number) => {
      const value = values[i];
      if (value === null || value === undefined) return false;
      if (props.keepZeros && !logScale) return true;
      return [values[i - 1], value, values[i + 1]].some((v) => (v ?? 0) > floor);
    };
    let d = "";
    values.forEach((value, i) => {
      if (!drawable(i)) return;
      const point = `${px(x[i]).toFixed(2)} ${py(value!).toFixed(2)}`;
      if (drawable(i - 1)) d += `L${point}`;
      else d += `M${point}${drawable(i + 1) ? "" : "h0"}`; // isolated point
    });
    return d;
  };

  const nearest = (target: number) => {
    let best = 0;
    for (let i = 1; i < x.length; i++) {
      if (Math.abs(x[i] - target) < Math.abs(x[best] - target)) best = i;
    }
    return best;
  };
  const onMove = (event: PointerEvent) => {
    const box = (event.currentTarget as SVGSVGElement).getBoundingClientRect();
    const at = ((event.clientX - box.left) / box.width) * WIDTH;
    if (at < MARGIN.left - 6 || at > MARGIN.left + PLOT_W + 6) return setCursor(null);
    setCursor(nearest(xMin + ((at - MARGIN.left) / PLOT_W) * (xMax - xMin)));
  };
  const onKey = (event: KeyboardEvent) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!move) return;
    event.preventDefault();
    setCursor((i) => Math.min(x.length - 1, Math.max(0, (i ?? 0) + move)));
  };

  const active = cursor !== null && cursor < x.length ? cursor : null;
  const readout =
    active === null
      ? []
      : visible
          .filter((s) => (s.values[active] ?? 0) > ABSENT)
          .sort((a, b) => b.values[active]! - a.values[active]!);
  const left = active === null ? 0 : (px(x[active]) / WIDTH) * 100;

  return (
    <div class="pcw-chart">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`${props.yLabel} versus ${props.xLabel}. Use the arrow keys to move along the curve.`}
        tabIndex={0}
        onPointerMove={onMove}
        onPointerLeave={() => setCursor(null)}
        onKeyDown={onKey}
        onBlur={() => setCursor(null)}
      >
        {yTicks.map((tick) => (
          <g key={`y${tick}`}>
            <line class="pcw-grid-line" x1={MARGIN.left} x2={MARGIN.left + PLOT_W} y1={py(tick)} y2={py(tick)} />
            <text x={MARGIN.left - 8} y={py(tick) + 4} text-anchor="end">
              {String(tick)}
            </text>
          </g>
        ))}
        {niceTicks(xMin, xMax).map((tick) => (
          <g key={`x${tick}`}>
            <line class="pcw-grid-line" x1={px(tick)} x2={px(tick)} y1={MARGIN.top} y2={MARGIN.top + PLOT_H} />
            <text x={px(tick)} y={MARGIN.top + PLOT_H + 16} text-anchor="middle">
              {tick}
            </text>
          </g>
        ))}
        <rect class="pcw-frame" x={MARGIN.left} y={MARGIN.top} width={PLOT_W} height={PLOT_H} />
        <text class="pcw-axis-label" x={MARGIN.left + PLOT_W / 2} y={HEIGHT - 6} text-anchor="middle">
          {props.xLabel}
        </text>
        <text
          class="pcw-axis-label"
          transform={`translate(14 ${MARGIN.top + PLOT_H / 2}) rotate(-90)`}
          text-anchor="middle"
        >
          {props.yLabel}
        </text>
        {visible.map((s) => (
          <path
            key={s.name}
            d={path(s.values)}
            fill="none"
            stroke={s.color}
            stroke-width="2"
            stroke-dasharray={s.dash}
            stroke-linejoin="round"
            stroke-linecap={s.dash ? "butt" : "round"}
          />
        ))}
        {active !== null && (
          <g>
            <line class="pcw-cursor" x1={px(x[active])} x2={px(x[active])} y1={MARGIN.top} y2={MARGIN.top + PLOT_H} />
            {readout.map((s) => (
              <circle key={s.name} class="pcw-dot" cx={px(x[active])} cy={py(s.values[active]!)} r="4" fill={s.color} />
            ))}
          </g>
        )}
      </svg>
      {active !== null && (
        <div class="pcw-tooltip" style={left > 55 ? `right:${100 - left + 2}%` : `left:${left + 2}%`}>
          <b>{props.formatX(x[active])}</b>
          {readout.map((s) => (
            <div key={s.name}>
              <i style={`border-color:${s.color};border-top-style:${s.dash ? "dashed" : "solid"}`} />
              <strong>{formatAmount(s.values[active]!)}</strong>
              <span>{s.name}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
