/** Phase diagram in SVG: binary (temperature x composition) or ternary isothermal section. */
import { useId, useState } from "preact/hooks";

import { niceTicks, seriesStyle } from "./chart";
import { displaySymbol } from "./elements";
import type { Amount } from "./result-common";
import type { Boundary, DiagramResult } from "./types";

const WIDTH = 720;
const BINARY = { height: 480, top: 16, right: 22, bottom: 44, left: 62 };
const SIDE = 580; // of the triangle
const HEIGHT_RATIO = Math.sqrt(3) / 2;
const TERNARY_HEIGHT = Math.round(SIDE * HEIGHT_RATIO) + 70;
const TIELINES = 25; // about how many are drawn per boundary
const REACH = 24; // px, how close the pointer must be to a boundary

type Point = [number, number];

interface Hit {
  boundary: number;
  point: number;
  side: number;
}

export function DiagramChart(props: {
  result: DiagramResult;
  amount: Amount;
  offset: number;
  degrees: string;
  tielines: boolean;
  invariants: boolean;
  names: string[];
  hidden: Set<string>;
  /** Part of the composition axis shown in a binary; the calculation always covers 0 to 1. */
  xRange: [number, number];
}) {
  const { result, amount, offset, names, hidden } = props;
  const { analysis, system } = result.request;
  const ternary = analysis.kind === "ternary";
  const [hit, setHit] = useState<Hit | null>(null);

  const i = system.elements.indexOf(analysis.x_element!);
  const j = ternary ? system.elements.indexOf(analysis.y_element!) : -1;
  const key = amount === "mole" ? "x" : "w";
  const height = ternary ? TERNARY_HEIGHT : BINARY.height;
  const plotW = WIDTH - BINARY.left - BINARY.right;
  const plotH = BINARY.height - BINARY.top - BINARY.bottom;
  const low = ternary ? 0 : analysis.axis!.start - offset;
  const high = ternary ? 1 : analysis.axis!.stop - offset;
  const [first, last] = props.xRange;
  const xPosition = (fraction: number) => BINARY.left + ((fraction - first) / (last - first)) * plotW;
  // What falls outside the composition range is cut at the frame.
  const clipId = useId();
  const clip = ternary ? undefined : `url(#${clipId})`;
  const visible = (x: number) => ternary || (x >= BINARY.left - 0.5 && x <= BINARY.left + plotW + 0.5);
  const corner = { left: (WIDTH - SIDE) / 2, bottom: TERNARY_HEIGHT - 34 };

  /** Screen position of a composition (fraction of each element) at a temperature. */
  const place = (composition: number[], kelvin: number): Point => {
    if (ternary) {
      const x = composition[i];
      const y = composition[j];
      return [corner.left + (x + y / 2) * SIDE, corner.bottom - y * HEIGHT_RATIO * SIDE];
    }
    return [
      xPosition(composition[i]),
      BINARY.top + ((high - (kelvin - offset)) / (high - low)) * plotH,
    ];
  };
  const sidePoint = (boundary: Boundary, side: number, k: number) =>
    place(
      boundary.sides[side][key].map((column) => column[k]),
      boundary.temperatures[k],
    );
  const path = (points: Point[]) =>
    points.map(([x, y], n) => `${n ? "L" : "M"}${x.toFixed(2)} ${y.toFixed(2)}`).join("");

  const boundaries = result.boundaries.map((boundary) => {
    const sides = [0, 1].map((side) => boundary.temperatures.map((_, k) => sidePoint(boundary, side, k)));
    return { boundary, sides };
  });
  const shown = (boundary: Boundary, side: number) => !hidden.has(boundary.sides[side].phase);

  const onMove = (event: PointerEvent) => {
    const box = (event.currentTarget as SVGSVGElement).getBoundingClientRect();
    const px = ((event.clientX - box.left) / box.width) * WIDTH;
    const py = ((event.clientY - box.top) / box.height) * height;
    let best: Hit | null = null;
    let distance = REACH;
    boundaries.forEach(({ boundary, sides }, index) => {
      sides.forEach((points, side) => {
        if (!shown(boundary, side)) return;
        points.forEach(([x, y], k) => {
          if (!visible(x)) return;
          const d = Math.hypot(x - px, y - py);
          if (d < distance) {
            distance = d;
            best = { boundary: index, point: k, side };
          }
        });
      });
    });
    setHit(best);
  };

  // A new result may have fewer boundaries than the one that was hovered.
  const active = hit && result.boundaries[hit.boundary]?.temperatures[hit.point] !== undefined ? hit : null;
  const hovered = active ? boundaries[active.boundary] : null;
  const anchor = hovered ? hovered.sides[active!.side][active!.point] : null;
  const label = (side: Boundary["sides"][number], k: number) =>
    (ternary ? system.elements : [analysis.x_element!])
      .map((element) => `${displaySymbol(element)} ${side[key][system.elements.indexOf(element)][k].toFixed(4)}`)
      .join(", ");

  const top: Point = [corner.left + SIDE / 2, corner.bottom - SIDE * HEIGHT_RATIO];

  return (
    <div class="pcw-chart">
      <svg
        viewBox={`0 0 ${WIDTH} ${height}`}
        role="img"
        aria-label={`${ternary ? "Isothermal section" : "Binary phase diagram"} of ${system.elements.map(displaySymbol).join("-")}`}
        onPointerMove={onMove}
        onPointerLeave={() => setHit(null)}
      >
        {ternary ? (
          <g>
            {[0.2, 0.4, 0.6, 0.8].map((t) => {
              const at = (x: number, y: number) =>
                `${corner.left + (x + y / 2) * SIDE} ${corner.bottom - y * HEIGHT_RATIO * SIDE}`;
              return (
                <g key={t}>
                  <path class="pcw-grid-line" d={`M${at(t, 0)}L${at(t, 1 - t)}M${at(0, t)}L${at(1 - t, t)}M${at(t, 0)}L${at(0, t)}`} />
                  <text x={corner.left + t * SIDE} y={corner.bottom + 14} text-anchor="middle">
                    {t}
                  </text>
                  <text x={corner.left + (1 - t / 2) * SIDE + 8} y={corner.bottom - t * HEIGHT_RATIO * SIDE + 4}>
                    {t}
                  </text>
                </g>
              );
            })}
            <path class="pcw-frame" d={`${path([[corner.left, corner.bottom], [corner.left + SIDE, corner.bottom], top])}Z`} />
            <text class="pcw-corner" x={corner.left - 8} y={corner.bottom + 16} text-anchor="end">
              {displaySymbol(analysis.other!)}
            </text>
            <text class="pcw-corner" x={corner.left + SIDE + 8} y={corner.bottom + 16}>
              {displaySymbol(analysis.x_element!)}
            </text>
            <text class="pcw-corner" x={top[0]} y={top[1] - 10} text-anchor="middle">
              {displaySymbol(analysis.y_element!)}
            </text>
          </g>
        ) : (
          <g>
            {niceTicks(low, high, 7).map((tick) => {
              const y = BINARY.top + ((high - tick) / (high - low)) * plotH;
              return (
                <g key={`y${tick}`}>
                  <line class="pcw-grid-line" x1={BINARY.left} x2={BINARY.left + plotW} y1={y} y2={y} />
                  <text x={BINARY.left - 8} y={y + 4} text-anchor="end">
                    {tick}
                  </text>
                </g>
              );
            })}
            <clipPath id={clipId}>
              <rect x={BINARY.left} y={BINARY.top} width={plotW} height={plotH} />
            </clipPath>
            {niceTicks(first, last, 10).map((tick) => {
              const x = xPosition(tick);
              return (
                <g key={`x${tick}`}>
                  <line class="pcw-grid-line" x1={x} x2={x} y1={BINARY.top} y2={BINARY.top + plotH} />
                  <text x={x} y={BINARY.top + plotH + 16} text-anchor="middle">
                    {tick}
                  </text>
                </g>
              );
            })}
            <rect class="pcw-frame" x={BINARY.left} y={BINARY.top} width={plotW} height={plotH} />
            <text class="pcw-axis-label" x={BINARY.left + plotW / 2} y={BINARY.height - 6} text-anchor="middle">
              {amount === "mole" ? "Mole" : "Mass"} fraction of {displaySymbol(analysis.x_element!)}
            </text>
            <text
              class="pcw-axis-label"
              transform={`translate(14 ${BINARY.top + plotH / 2}) rotate(-90)`}
              text-anchor="middle"
            >
              Temperature ({props.degrees})
            </text>
          </g>
        )}

        <g clip-path={clip}>
        {props.tielines && (
          <path
            class="pcw-tieline"
            d={boundaries
              .filter(({ boundary }) => shown(boundary, 0) && shown(boundary, 1))
              .map(({ boundary, sides }) => {
                const stride = Math.max(1, Math.floor(boundary.temperatures.length / TIELINES));
                return sides[0]
                  .map((point, k) => (k % stride ? "" : path([point, sides[1][k]])))
                  .join("");
              })
              .join("")}
          />
        )}
        {boundaries.map(({ boundary, sides }, index) =>
          sides.map((points, side) => {
            if (!shown(boundary, side)) return null;
            const style = seriesStyle(names.indexOf(boundary.sides[side].phase));
            return (
              <path
                key={`${index}-${side}`}
                d={`${path(points)}${points.length === 1 ? "h0" : ""}`}
                fill="none"
                stroke={style.color}
                stroke-width={points.length === 1 ? 5 : 2}
                stroke-dasharray={style.dash}
                stroke-linecap={style.dash ? "butt" : "round"}
                stroke-linejoin="round"
              />
            );
          }),
        )}
        {props.invariants &&
          result.invariants.map((invariant, index) => {
            const points = invariant[key].map((c) => place(c, invariant.temperature));
            if (!ternary) points.sort((a, b) => a[0] - b[0]);
            return <path key={index} class="pcw-invariant" d={`${path(points)}${ternary ? "Z" : ""}`} />;
          })}

        </g>
        {hovered && (
          <g clip-path={clip}>
            <path class="pcw-cursor" d={path([hovered.sides[0][active!.point], hovered.sides[1][active!.point]])} />
            {[0, 1].map((side) => (
              <circle
                key={side}
                class="pcw-dot"
                cx={hovered.sides[side][active!.point][0]}
                cy={hovered.sides[side][active!.point][1]}
                r="4"
                fill={seriesStyle(names.indexOf(hovered.boundary.sides[side].phase)).color}
              />
            ))}
          </g>
        )}
      </svg>
      {hovered && anchor && (
        <div
          class="pcw-tooltip"
          style={`${anchor[0] > WIDTH * 0.55 ? `right:${100 - (anchor[0] / WIDTH) * 100 + 2}%` : `left:${(anchor[0] / WIDTH) * 100 + 2}%`};top:${Math.min(70, (anchor[1] / height) * 100 + 3)}%`}
        >
          <b>
            {(hovered.boundary.temperatures[active!.point] - offset).toFixed(1)} {props.degrees}
          </b>
          {hovered.boundary.sides.map((side, n) => {
            const style = seriesStyle(names.indexOf(side.phase));
            return (
              <div key={n}>
                <i style={`border-color:${style.color};border-top-style:${style.dash ? "dashed" : "solid"}`} />
                <strong>{side.phase}</strong>
                <span>{label(side, active!.point)}</span>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
