/** Solidification curve: temperature x solid fraction, in regions by set of phases. */
import { useState } from "preact/hooks";

import { niceTicks } from "./chart";
import type { Region } from "./types";

/** The first region (liquid only) is neutral; the others follow a fixed color order. */
const COLORS = [
  "#e3222b",
  "#008a17",
  "#257de0",
  "#00b894",
  "#6a4ce2",
  "#f2a600",
  "#ee7fac",
  "#f47230",
];
export const regionColor = (index: number) =>
  index === 0 ? "#1f2733" : COLORS[(index - 1) % COLORS.length];

const WIDTH = 720;
const HEIGHT = 460;
const MARGIN = { top: 18, right: 22, bottom: 42, left: 62 };
const PLOT_W = WIDTH - MARGIN.left - MARGIN.right;
const PLOT_H = HEIGHT - MARGIN.top - MARGIN.bottom;
const LABEL_SPACE = 16;

export interface Curve {
  solid: number[];
  temperature: number[];
}

/** Index of the region that step ``step`` belongs to (the stretch that ends at it). */
export const regionOf = (regions: Region[], step: number) =>
  Math.max(
    0,
    regions.findIndex((r) => step <= r.end),
  );

/** Interpolates the temperature at a solid fraction (which never decreases along the curve). */
function temperatureAt(curve: Curve, solid: number): number | null {
  const { solid: x, temperature: y } = curve;
  for (let i = 1; i < x.length; i++) {
    if (solid <= x[i] && solid >= x[i - 1]) {
      return x[i] === x[i - 1] ? y[i] : y[i - 1] + ((y[i] - y[i - 1]) * (solid - x[i - 1])) / (x[i] - x[i - 1]);
    }
  }
  return null;
}

export function SolidificationChart(props: {
  curve: Curve;
  regions: Region[];
  equilibrium: Curve | null;
  transitionLines: boolean;
  highlight: number | null;
  unit: string;
  xLabel: string;
}) {
  const { curve, regions, equilibrium, highlight, unit } = props;
  const [cursor, setCursor] = useState<number | null>(null);
  const { solid, temperature } = curve;

  const all = [...temperature, ...(equilibrium?.temperature ?? [])];
  const margin = (Math.max(...all) - Math.min(...all)) * 0.05 || 1;
  const low = Math.min(...all) - margin;
  const high = Math.max(...all) + margin;
  const px = (value: number) => MARGIN.left + value * PLOT_W;
  const py = (value: number) => MARGIN.top + ((high - value) / (high - low)) * PLOT_H;
  const line = (c: Curve, start: number, end: number) =>
    c.solid
      .slice(start, end + 1)
      .map((x, i) => `${i ? "L" : "M"}${px(x).toFixed(2)} ${py(c.temperature[start + i]).toFixed(2)}`)
      .join("");

  /** Point halfway along the length of the region, for its number. */
  const middle = ({ start, end }: Region): [number, number] => {
    const points = solid.slice(start, end + 1).map((x, i) => [px(x), py(temperature[start + i])]);
    const lengths = points.slice(1).map((p, i) => Math.hypot(p[0] - points[i][0], p[1] - points[i][1]));
    let half = lengths.reduce((a, b) => a + b, 0) / 2;
    for (let i = 0; i < lengths.length; i++) {
      if (half <= lengths[i]) {
        const t = lengths[i] ? half / lengths[i] : 0;
        return [
          points[i][0] + t * (points[i + 1][0] - points[i][0]),
          points[i][1] + t * (points[i + 1][1] - points[i][1]),
        ];
      }
      half -= lengths[i];
    }
    return points[0] as [number, number];
  };
  // Regions too short for two numbers share the label, as in "6/7".
  const labels: { x: number; y: number; regions: number[] }[] = [];
  regions.forEach((region, index) => {
    const [x, y] = middle(region);
    const last = labels[labels.length - 1];
    if (last && Math.hypot(x - last.x, y - last.y) < LABEL_SPACE) last.regions.push(index);
    else labels.push({ x, y, regions: [index] });
  });

  const onMove = (event: PointerEvent) => {
    const box = (event.currentTarget as SVGSVGElement).getBoundingClientRect();
    const at = (((event.clientX - box.left) / box.width) * WIDTH - MARGIN.left) / PLOT_W;
    if (at < -0.01 || at > 1.01) return setCursor(null);
    setCursor(Math.min(1, Math.max(0, at)));
  };
  const onKey = (event: KeyboardEvent) => {
    const move = { ArrowLeft: -0.01, ArrowRight: 0.01 }[event.key];
    if (!move) return;
    event.preventDefault();
    setCursor((value) => Math.min(1, Math.max(0, (value ?? 0) + move)));
  };

  const found = cursor === null ? -1 : solid.findIndex((x) => x >= cursor);
  const step = found < 0 ? solid.length - 1 : found;
  const active = cursor === null ? null : regionOf(regions, step);
  const scheilT = cursor === null ? null : temperatureAt(curve, cursor);
  const equilibriumT = cursor === null || !equilibrium ? null : temperatureAt(equilibrium, cursor);
  const left = cursor === null ? 0 : (px(cursor) / WIDTH) * 100;

  return (
    <div class="pcw-chart">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Phases formed along solidification. Use the arrow keys to move along the curve."
        tabIndex={0}
        onPointerMove={onMove}
        onPointerLeave={() => setCursor(null)}
        onKeyDown={onKey}
        onBlur={() => setCursor(null)}
      >
        {niceTicks(low, high, 7).map((tick) => (
          <g key={`y${tick}`}>
            <line class="pcw-grid-line" x1={MARGIN.left} x2={MARGIN.left + PLOT_W} y1={py(tick)} y2={py(tick)} />
            <text x={MARGIN.left - 8} y={py(tick) + 4} text-anchor="end">
              {tick}
            </text>
          </g>
        ))}
        {[0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1].map((tick) => (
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
          Temperature ({unit})
        </text>

        {props.transitionLines &&
          regions.map((region, i) =>
            solid[region.start] < 1e-6 ? null : (
            <g key={`t${region.start}`} opacity={highlight === null || highlight === i ? 1 : 0.2}>
              <line
                x1={MARGIN.left}
                x2={px(solid[region.start])}
                y1={py(temperature[region.start])}
                y2={py(temperature[region.start])}
                stroke={regionColor(i)}
                stroke-dasharray="2 3"
              />
              <text x={MARGIN.left + 4} y={py(temperature[region.start]) - 3}>
                {i + 1}: {temperature[region.start].toFixed(1)}
              </text>
            </g>
            ),
          )}

        {equilibrium && (
          <path
            class="pcw-equilibrium"
            d={line(equilibrium, 0, equilibrium.solid.length - 1)}
          />
        )}
        {regions.map((region, index) => (
          <g key={`r${index}`} opacity={highlight === null || highlight === index ? 1 : 0.2}>
            <path
              d={line(curve, region.start, region.end)}
              fill="none"
              stroke={regionColor(index)}
              stroke-width={highlight === index ? 4.5 : 2.5}
              stroke-linejoin="round"
            />
            <circle cx={px(solid[region.start])} cy={py(temperature[region.start])} r="3" fill={regionColor(index)} />
          </g>
        ))}
        {labels.map((label) => (
          <text key={label.regions[0]} class="pcw-region-number" x={label.x + 6} y={label.y - 6}>
            {label.regions.map((index) => index + 1).join("/")}
          </text>
        ))}

        {cursor !== null && scheilT !== null && (
          <g>
            <line class="pcw-cursor" x1={px(cursor)} x2={px(cursor)} y1={MARGIN.top} y2={MARGIN.top + PLOT_H} />
            <circle class="pcw-dot" cx={px(cursor)} cy={py(scheilT)} r="4" fill={regionColor(active!)} />
          </g>
        )}
      </svg>
      {cursor !== null && scheilT !== null && (
        <div
          class="pcw-tooltip pcw-low"
          style={left > 55 ? `right:${100 - left + 2}%` : `left:${left + 2}%`}
        >
          <b>Solid: {cursor.toFixed(3)}</b>
          <div>
            <i style={`border-color:${regionColor(active!)}`} />
            <strong>
              {scheilT.toFixed(1)} {unit}
            </strong>
            <span>region {active! + 1}</span>
          </div>
          <div>{regions[active!].phases.join(", ")}</div>
          {equilibriumT !== null && (
            <div>
              <span>
                equilibrium: {equilibriumT.toFixed(1)} {unit}
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
