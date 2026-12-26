/** Results of a phase diagram: plot, legend, three-phase equilibria and export. */
import { useState } from "preact/hooks";

import { type Series, seriesStyle } from "./chart";
import { Group, TextField } from "./components";
import { DiagramChart } from "./diagram-chart";
import { displaySymbol } from "./elements";
import {
  type Amount,
  BasisSwitches,
  degrees,
  download,
  Legend,
  offset,
  type Unit,
  Warnings,
} from "./result-common";
import type { DiagramResult, Send, State } from "./types";

export function DiagramPanel(props: { state: State; send: Send; result: DiagramResult }) {
  const { state, send, result } = props;
  const amount = state.analysis.phase_amount as Amount;
  const [unit, setUnit] = useState<Unit>(state.analysis.temperature_unit as Unit);
  const [tielines, setTielines] = useState(true);
  const [invariants, setInvariants] = useState(true);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [limits, setLimits] = useState<[string, string]>(["0", "1"]);

  const { system, analysis } = result.request;
  const ternary = analysis.kind === "ternary";
  const key = amount === "mole" ? "x" : "w";
  const names = [
    ...new Set([
      ...result.boundaries.flatMap((b) => b.sides.map((s) => s.phase)),
      ...result.invariants.flatMap((i) => i.phases),
    ]),
  ].sort();
  const series: Series[] = names.map((name, index) => ({ name, values: [], ...seriesStyle(index) }));
  const [from, to] = limits.map((text) => (text.trim() ? Number(text.replace(",", ".")) : NaN));
  const validRange = from >= 0 && to <= 1 && from < to;
  const celsius = (kelvin: number) => kelvin - offset(unit);
  // Elements whose fraction identifies a composition: the plotted ones.
  const shownElements = ternary ? [analysis.x_element!, analysis.y_element!] : [analysis.x_element!];
  const describe = (composition: number[]) =>
    shownElements
      .map((el) => `${displaySymbol(el)} ${composition[system.elements.indexOf(el)].toFixed(4)}`)
      .join(", ");

  const title = ternary
    ? `${system.elements.map(displaySymbol).join("-")} at ${celsius(analysis.temperature!).toFixed(1)} ${degrees(unit)}`
    : `${system.elements.map(displaySymbol).join("-")} phase diagram`;

  const exportBoundaries = () => {
    const header = ["boundary", `T_${unit}`];
    for (const n of [1, 2]) header.push(`phase_${n}`, ...system.elements.map((el) => `${key}_${el}_${n}`));
    const rows = result.boundaries.flatMap((boundary, number) =>
      boundary.temperatures.map((t, k) => [
        number + 1,
        celsius(t),
        ...boundary.sides.flatMap((side) => [side.phase, ...side[key].map((column) => column[k])]),
      ]),
    );
    download(`${analysis.kind}_${system.elements.join("-")}_${amount}.csv`, header, rows);
  };

  return (
    <div class={state.result_stale ? "pcw-result pcw-stale" : "pcw-result"}>
      <Warnings warnings={result.warnings} />
      <div class="pcw-row pcw-between">
        <b>
          {title} · {system.database}
        </b>
        <span class="pcw-hint">
          {result.boundaries.length} boundaries in {result.elapsed.toFixed(1)} s
        </span>
      </div>
      <div class="pcw-row">
        <BasisSwitches send={send} amount={amount} unit={unit} onUnit={setUnit} />
        <label>
          <input type="checkbox" checked={tielines} onChange={() => setTielines(!tielines)} />
          Tie-lines
        </label>
        <label>
          <input type="checkbox" checked={invariants} onChange={() => setInvariants(!invariants)} />
          Three-phase equilibria
        </label>
      </div>
      {!ternary && (
        <div class="pcw-grid">
          {(["from", "to"] as const).map((end, n) => (
            <TextField
              key={end}
              label={`Composition ${end}`}
              suffix={`${key}(${displaySymbol(analysis.x_element!)})`}
              numeric
              value={limits[n]}
              invalid={!validRange}
              onCommit={(text) => setLimits(n ? [limits[0], text] : [text, limits[1]])}
            />
          ))}
        </div>
      )}
      {!ternary && !validRange && (
        <p class="pcw-hint">Use two fractions between 0 and 1, the first one smaller.</p>
      )}
      <DiagramChart
        result={result}
        amount={amount}
        offset={offset(unit)}
        degrees={degrees(unit)}
        tielines={tielines}
        invariants={invariants}
        names={names}
        hidden={hidden}
        xRange={validRange ? [from, to] : [0, 1]}
      />
      <Legend series={series} hidden={hidden} onChange={setHidden} />

      {result.invariants.length > 0 && (
        <Group title={`Three-phase equilibria (${amount} fraction)`}>
          <div class="pcw-scrolltable">
            <table class="pcw-table">
              <thead>
                <tr>
                  {!ternary && <th>Temperature ({degrees(unit)})</th>}
                  <th>Phase 1</th>
                  <th>Phase 2</th>
                  <th>Phase 3</th>
                </tr>
              </thead>
              <tbody>
                {result.invariants.map((invariant, index) => (
                  <tr key={index}>
                    {!ternary && <td>{celsius(invariant.temperature).toFixed(1)}</td>}
                    {invariant.phases.map((phase, n) => (
                      <td key={n}>
                        <b>{phase}</b>
                        <small>{describe(invariant[key][n])}</small>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Group>
      )}
      <div class="pcw-row">
        <button type="button" class="pcw-button" onClick={exportBoundaries}>
          Download CSV
        </button>
        <span class="pcw-hint">
          In Python: <code>widget.plot()</code>
        </span>
      </div>
    </div>
  );
}
