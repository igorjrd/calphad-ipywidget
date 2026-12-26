/** Results of a material-to-material section: plot, legend, invariants and export. */
import { useState } from "preact/hooks";

import { type Series, seriesStyle } from "./chart";
import { Group, Tabs } from "./components";
import { CompositionRange, useCompositionRange } from "./composition-range";
import { displaySymbol } from "./elements";
import { IsoplethChart } from "./isopleth-chart";
import {
  type Amount,
  basisName,
  degrees,
  download,
  Legend,
  offset,
  type Unit,
  Warnings,
} from "./result-common";
import type { CalculationRequest, IsoplethResult, Side, State } from "./types";

/** E.g. ``Fe-18Cr-8Ni``. */
export function materialName({ analysis }: CalculationRequest, side: Side) {
  const material = analysis[`material_${side}`]!;
  const balance = analysis[`balance_${side}`]!;
  // A material without its balance element is named after its main one.
  const head =
    balance in material ? balance : Object.keys(material).reduce((a, b) => (material[b] > material[a] ? b : a));
  const parts = Object.entries(material)
    .filter(([element]) => element !== head)
    .map(([element, value]) => `${Number((value * 100).toPrecision(6))}${displaySymbol(element)}`);
  return [displaySymbol(head), ...parts].join("-");
}

export function IsoplethPanel(props: { state: State; result: IsoplethResult }) {
  const { state, result } = props;
  const { system, analysis } = result.request;
  // Starts in the basis in which the materials were given.
  const [amount, setAmount] = useState<Amount>(analysis.composition_basis!);
  const [unit, setUnit] = useState<Unit>(state.analysis.temperature_unit as Unit);
  const [invariants, setInvariants] = useState(true);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const compositionRange = useCompositionRange();

  const key = amount === "mole" ? "x" : "w";
  const names = [
    ...new Set([
      ...result.lines.flatMap((line) => [line.zero_phase, ...line.phases]),
      ...result.invariants.flatMap((i) => i.phases),
    ]),
  ].sort();
  const zero = new Set(result.lines.map((line) => line.zero_phase));
  const series: Series[] = names
    .map((name, index) => ({ name, values: [], ...seriesStyle(index) }))
    .filter((s) => zero.has(s.name));
  const celsius = (kelvin: number) => kelvin - offset(unit);
  const b = materialName(result.request, "b");

  const exportLines = () =>
    download(
      `isopleth_${system.elements.join("-")}_${amount}.csv`,
      ["line", "zero_phase", "other_phases", `${key}_B`, `T_${unit}`],
      result.lines.flatMap((line, number) =>
        line.temperatures.map((t, k) => [
          number + 1,
          line.zero_phase,
          line.phases.join(" + "),
          line[key][k],
          celsius(t),
        ]),
      ),
    );

  return (
    <div class={state.result_stale ? "pcw-result pcw-stale" : "pcw-result"}>
      <Warnings warnings={result.warnings} />
      <div class="pcw-row pcw-between">
        <b>
          {materialName(result.request, "a")} to {b} (
          {analysis.composition_basis === "mass" ? "wt" : "mol"} %) · {system.database}
        </b>
        <span class="pcw-hint">
          {result.lines.length} lines in {result.elapsed.toFixed(1)} s
        </span>
      </div>
      <div class="pcw-row">
        <Tabs<Amount>
          className="pcw-switch"
          items={[
            ["mole", "Mole fraction"],
            ["mass", "Mass fraction"],
          ]}
          active={amount}
          onChange={setAmount}
        />
        <Tabs<Unit>
          className="pcw-switch"
          items={[
            ["C", "°C"],
            ["K", "K"],
          ]}
          active={unit}
          onChange={setUnit}
        />
        <label>
          <input type="checkbox" checked={invariants} onChange={() => setInvariants(!invariants)} />
          Invariant reactions
        </label>
      </div>
      <CompositionRange {...compositionRange} suffix={`${key}(B)`} />
      <IsoplethChart
        result={result}
        amount={amount}
        offset={offset(unit)}
        degrees={degrees(unit)}
        axisLabel={`${basisName(amount)} fraction of ${b}`}
        invariants={invariants}
        names={names}
        hidden={hidden}
        xRange={compositionRange.range}
      />
      <p class="pcw-hint">Each color is a line where that phase has zero amount.</p>
      <Legend series={series} hidden={hidden} onChange={setHidden} />

      {result.invariants.length > 0 && (
        <Group title="Invariant reactions">
          <div class="pcw-scrolltable">
            <table class="pcw-table">
              <thead>
                <tr>
                  <th>Temperature ({degrees(unit)})</th>
                  <th>{basisName(amount)} fraction of B</th>
                  <th>Phases</th>
                </tr>
              </thead>
              <tbody>
                {result.invariants.map((invariant, index) => (
                  <tr key={index}>
                    <td>{celsius(invariant.temperature).toFixed(1)}</td>
                    <td>{invariant[key].map((v) => v.toFixed(4)).join(" to ")}</td>
                    <td>{invariant.phases.join(" + ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Group>
      )}
      <div class="pcw-row">
        <button type="button" class="pcw-button" onClick={exportLines}>
          Download CSV
        </button>
        <span class="pcw-hint">
          In Python: <code>widget.plot()</code>
        </span>
      </div>
    </div>
  );
}
