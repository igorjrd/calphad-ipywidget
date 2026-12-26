/** Material-to-material section in SVG: temperature against the fraction of material B. */
import { useId, useState } from "preact/hooks";

import { niceTicks, seriesStyle } from "./chart";
import type { Amount } from "./result-common";
import type { IsoplethResult } from "./types";

const WIDTH = 720;
const HEIGHT = 480;
const MARGIN = { top: 16, right: 22, bottom: 44, left: 62 };
const REACH = 24; // px, how close the pointer must be to a line

export function IsoplethChart(props: {
  result: IsoplethResult;
  amount: Amount;
  offset: number;
  degrees: string;
  axisLabel: string;
  invariants: boolean;
  names: string[];
  hidden: Set<string>;
  xRange: [number, number];
}) {
  const { result, offset, names, hidden } = props;
  const axis = result.request.analysis.axis!;
  const key = props.amount === "mole" ? "x" : "w";
  const [hit, setHit] = useState<{ line: number; point: number } | null>(null);
  const clipId = useId();

  const plotW = WIDTH - MARGIN.left - MARGIN.right;
  const plotH = HEIGHT - MARGIN.top - MARGIN.bottom;
  const low = axis.start - offset;
  const high = axis.stop - offset;
  const [first, last] = props.xRange;
  const px = (fraction: number) => MARGIN.left + ((fraction - first) / (last - first)) * plotW;
  const py = (value: number) => MARGIN.top + ((high - value) / (high - low)) * plotH;
  const path = (points: [number, number][]) =>
    points.map(([x, y], n) => `${n ? "L" : "M"}${x.toFixed(2)} ${y.toFixed(2)}`).join("");
  const lines = result.lines.map((line) =>
    line.temperatures.map((t, k) => [px(line[key][k]), py(t - offset)] as [number, number]),
  );

  const onMove = (event: PointerEvent) => {
    const box = (event.currentTarget as SVGSVGElement).getBoundingClientRect();
    const x = ((event.clientX - box.left) / box.width) * WIDTH;
    const y = ((event.clientY - box.top) / box.height) * HEIGHT;
    let best: { line: number; point: number } | null = null;
    let distance = REACH;
    lines.forEach((points, line) => {
      if (hidden.has(result.lines[line].zero_phase)) return;
      points.forEach(([a, b], point) => {
        if (a < MARGIN.left - 0.5 || a > MARGIN.left + plotW + 0.5) return;
        const d = Math.hypot(a - x, b - y);
        if (d < distance) {
          distance = d;
          best = { line, point };
        }
      });
    });
    setHit(best);
  };

  // A new result may have fewer lines than the one that was hovered.
  const active = hit && result.lines[hit.line]?.temperatures[hit.point] !== undefined ? hit : null;
  const line = active ? result.lines[active.line] : null;
  const anchor = active ? lines[active.line][active.point] : null;

  return (
    <div class="pcw-chart">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Material-to-material section"
        onPointerMove={onMove}
        onPointerLeave={() => setHit(null)}
      >
        <clipPath id={clipId}>
          <rect x={MARGIN.left} y={MARGIN.top} width={plotW} height={plotH} />
        </clipPath>
        {niceTicks(low, high, 7).map((tick) => (
          <g key={`y${tick}`}>
            <line class="pcw-grid-line" x1={MARGIN.left} x2={MARGIN.left + plotW} y1={py(tick)} y2={py(tick)} />
            <text x={MARGIN.left - 8} y={py(tick) + 4} text-anchor="end">
              {tick}
            </text>
          </g>
        ))}
        {niceTicks(first, last, 10).map((tick) => (
          <g key={`x${tick}`}>
            <line class="pcw-grid-line" x1={px(tick)} x2={px(tick)} y1={MARGIN.top} y2={MARGIN.top + plotH} />
            <text x={px(tick)} y={MARGIN.top + plotH + 16} text-anchor="middle">
              {tick}
            </text>
          </g>
        ))}
        <rect class="pcw-frame" x={MARGIN.left} y={MARGIN.top} width={plotW} height={plotH} />
        <text class="pcw-axis-label" x={MARGIN.left + plotW / 2} y={HEIGHT - 6} text-anchor="middle">
          {props.axisLabel}
        </text>
        <text class="pcw-axis-label" transform={`translate(14 ${MARGIN.top + plotH / 2}) rotate(-90)`} text-anchor="middle">
          Temperature ({props.degrees})
        </text>

        <g clip-path={`url(#${clipId})`}>
          {lines.map((points, index) => {
            const zero = result.lines[index].zero_phase;
            if (hidden.has(zero)) return null;
            const style = seriesStyle(names.indexOf(zero));
            return (
              <path
                key={index}
                d={`${path(points)}${points.length === 1 ? "h0" : ""}`}
                fill="none"
                stroke={style.color}
                stroke-width={points.length === 1 ? 5 : 2}
                stroke-dasharray={style.dash}
                stroke-linecap={style.dash ? "butt" : "round"}
                stroke-linejoin="round"
              />
            );
          })}
          {props.invariants &&
            result.invariants.map((invariant, index) => (
              <path
                key={index}
                class="pcw-invariant"
                d={path(invariant[key].map((c) => [px(c), py(invariant.temperature - offset)]))}
              />
            ))}
          {line && anchor && (
            <circle
              class="pcw-dot"
              cx={anchor[0]}
              cy={anchor[1]}
              r="4"
              fill={seriesStyle(names.indexOf(line.zero_phase)).color}
            />
          )}
        </g>
      </svg>
      {line && anchor && (
        <div
          class="pcw-tooltip"
          style={`${anchor[0] > WIDTH * 0.55 ? `right:${100 - (anchor[0] / WIDTH) * 100 + 2}%` : `left:${(anchor[0] / WIDTH) * 100 + 2}%`};top:${Math.min(70, (anchor[1] / HEIGHT) * 100 + 3)}%`}
        >
          <b>
            {(line.temperatures[active!.point] - offset).toFixed(1)} {props.degrees} · B ={" "}
            {line[key][active!.point].toFixed(4)}
          </b>
          <div>
            <strong>{line.zero_phase}</strong>
            <span>appears or disappears</span>
          </div>
          <div>
            <strong>{line.phases.join(" + ")}</strong>
            <span>on both sides</span>
          </div>
        </div>
      )}
    </div>
  );
}
