/** SVG chart of any quantities: x need not increase and y may have any range. */
import { useId, useState } from "preact/hooks";

import { niceTicks, type Series } from "./chart";

export interface Limits {
  xMin: string;
  xMax: string;
  yMin: string;
  yMax: string;
}

const WIDTH = 720;
const HEIGHT = 400;
const MARGIN = { top: 14, right: 18, bottom: 42, left: 76 };
const PLOT_W = WIDTH - MARGIN.left - MARGIN.right;
const PLOT_H = HEIGHT - MARGIN.top - MARGIN.bottom;

export const formatValue = (value: number) => {
  const size = Math.abs(value);
  if (value !== 0 && (size < 1e-3 || size >= 1e7)) return value.toExponential(2);
  return String(Number(value.toPrecision(6)));
};

/** Range of the data, with some room, replaced by the limits the user typed. */
function range(values: number[], low: string, high: string, pad: number): [number, number] {
  let min = values.length ? values.reduce((a, b) => Math.min(a, b)) : 0;
  let max = values.length ? values.reduce((a, b) => Math.max(a, b)) : 1;
  const room = (max - min) * pad || (pad ? Math.abs(max) * 0.05 || 1 : 0);
  min -= room;
  max += room;
  const typed = (text: string) => (text.trim() ? Number(text.replace(",", ".")) : NaN);
  if (Number.isFinite(typed(low))) min = typed(low);
  if (Number.isFinite(typed(high))) max = typed(high);
  return max > min ? [min, max] : [min, min + 1];
}

export function XYChart(props: {
  x: (number | null)[];
  series: Series[];
  hidden: Set<string>;
  logScale: boolean;
  limits: Limits;
  xLabel: string;
  yLabel: string;
  xName: string;
}) {
  const { x, limits, logScale } = props;
  const [cursor, setCursor] = useState<number | null>(null);
  const clip = `pcw-clip-${useId()}`;
  const visible = props.series.filter((s) => !props.hidden.has(s.name));
  /** In the scale of the axis; ``null`` where it cannot be drawn. */
  const scaled = (value: number | null) =>
    value === null || (logScale && value <= 0) ? null : logScale ? Math.log10(value) : value;
  const bound = (text: string) => {
    const value = Number(text.replace(",", "."));
    return text.trim() && logScale ? (value > 0 ? String(Math.log10(value)) : "") : text;
  };

  const known = (values: (number | null)[]) => values.filter((v): v is number => v !== null);
  const [xMin, xMax] = range(known(x), limits.xMin, limits.xMax, 0);
  const [yMin, yMax] = range(
    known(visible.flatMap((s) => s.values.map(scaled))),
    bound(limits.yMin),
    bound(limits.yMax),
    0.04,
  );
  const px = (value: number) => MARGIN.left + ((value - xMin) / (xMax - xMin)) * PLOT_W;
  const py = (value: number) => MARGIN.top + ((yMax - value) / (yMax - yMin)) * PLOT_H;
  const point = (s: Series, i: number): [number, number] | null => {
    const y = scaled(s.values[i]);
    return x[i] === null || y === null ? null : [px(x[i]!), py(y)];
  };
  const path = (s: Series) => {
    let d = "";
    x.forEach((_, i) => {
      const here = point(s, i);
      if (!here) return;
      const text = `${here[0].toFixed(2)} ${here[1].toFixed(2)}`;
      if (i > 0 && point(s, i - 1)) d += `L${text}`;
      else d += `M${text}${i + 1 < x.length && point(s, i + 1) ? "" : "h0"}`;
    });
    return d;
  };

  const onMove = (event: PointerEvent) => {
    const box = (event.currentTarget as SVGSVGElement).getBoundingClientRect();
    const atX = ((event.clientX - box.left) / box.width) * WIDTH;
    const atY = ((event.clientY - box.top) / box.height) * HEIGHT;
    let best: number | null = null;
    let distance = 60;
    visible.forEach((s) =>
      x.forEach((_, i) => {
        const here = point(s, i);
        if (!here) return;
        const d = Math.hypot(here[0] - atX, here[1] - atY);
        if (d < distance) [best, distance] = [i, d];
      }),
    );
    setCursor(best);
  };
  const onKey = (event: KeyboardEvent) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!move) return;
    event.preventDefault();
    setCursor((i) => Math.min(x.length - 1, Math.max(0, (i ?? 0) + move)));
  };

  const active = cursor !== null && x[cursor] !== null && cursor < x.length ? cursor : null;
  const left = active === null ? 0 : (px(x[active]!) / WIDTH) * 100;
  const yTicks = niceTicks(yMin, yMax, logScale ? Math.min(6, Math.ceil(yMax - yMin)) : 6);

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
        <clipPath id={clip}>
          <rect x={MARGIN.left - 2} y={MARGIN.top - 2} width={PLOT_W + 4} height={PLOT_H + 4} />
        </clipPath>
        {yTicks.map((tick) => (
          <g key={`y${tick}`}>
            <line class="pcw-grid-line" x1={MARGIN.left} x2={MARGIN.left + PLOT_W} y1={py(tick)} y2={py(tick)} />
            <text x={MARGIN.left - 8} y={py(tick) + 4} text-anchor="end">
              {formatValue(logScale ? 10 ** tick : tick)}
            </text>
          </g>
        ))}
        {niceTicks(xMin, xMax, 6).map((tick) => (
          <g key={`x${tick}`}>
            <line class="pcw-grid-line" x1={px(tick)} x2={px(tick)} y1={MARGIN.top} y2={MARGIN.top + PLOT_H} />
            <text x={px(tick)} y={MARGIN.top + PLOT_H + 16} text-anchor="middle">
              {formatValue(tick)}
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
        <g clip-path={`url(#${clip})`}>
          {visible.map((s) => (
            <path
              key={s.name}
              d={path(s)}
              fill="none"
              stroke={s.color}
              stroke-width="2"
              stroke-dasharray={s.dash}
              stroke-linejoin="round"
              stroke-linecap={s.dash ? "butt" : "round"}
            />
          ))}
          {active !== null &&
            visible.map((s) => {
              const here = point(s, active);
              return here && <circle key={s.name} class="pcw-dot" cx={here[0]} cy={here[1]} r="4" fill={s.color} />;
            })}
        </g>
      </svg>
      {active !== null && (
        <div class="pcw-tooltip" style={left > 55 ? `right:${100 - left + 2}%` : `left:${left + 2}%`}>
          <b>
            {props.xName} = {formatValue(x[active]!)}
          </b>
          {visible
            .filter((s) => s.values[active] !== null)
            .map((s) => (
              <div key={s.name}>
                <i style={`border-color:${s.color};border-top-style:${s.dash ? "dashed" : "solid"}`} />
                <strong>{formatValue(s.values[active]!)}</strong>
                <span>{s.name}</span>
              </div>
            ))}
        </div>
      )}
    </div>
  );
}
