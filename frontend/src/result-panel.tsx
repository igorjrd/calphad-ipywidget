/** Plots (phase amounts and compositions), transitions and table of a result. */
import { useState } from "preact/hooks";

import { PhaseChart, type Series, seriesStyle } from "./chart";
import { Group, Select, Tabs } from "./components";
import { CustomPlot } from "./custom-plot";
import { displaySymbol } from "./elements";
import {
  type Amount,
  alloyTitle,
  BasisSwitches,
  basisName,
  DataSection,
  degrees,
  Legend,
  offset,
  type Unit,
  Warnings,
} from "./result-common";
import type { PlotData, Send, State, StepResult } from "./types";

type View = "amounts" | "composition" | "custom";

/** Phase that, on average, makes up most of the alloy. */
function mainPhase(result: StepResult) {
  const total = (values: number[]) => values.reduce((sum, v) => sum + v, 0);
  return result.phases.reduce((a, b) => (total(b.mole) > total(a.mole) ? b : a)).name;
}

export function ResultPanel(props: {
  state: State;
  send: Send;
  result: StepResult;
  plot: PlotData | null;
}) {
  const { state, send, result } = props;
  const amount = state.analysis.phase_amount as Amount;
  const [unit, setUnit] = useState<Unit>(state.analysis.temperature_unit as Unit);
  const [view, setView] = useState<View>("amounts");
  const [chosen, setChosen] = useState("");
  const [logScale, setLogScale] = useState(false);
  const [hiddenPhases, setHiddenPhases] = useState<Set<string>>(new Set());
  const [hiddenElements, setHiddenElements] = useState<Set<string>>(new Set());

  const composing = view === "composition";
  // The chosen phase may not exist in a new result.
  const phase = result.phases.find((p) => p.name === chosen) ?? result.phases.find((p) => p.name === mainPhase(result))!;
  const basis = basisName(amount);

  const x = result.temperatures.map((t) => t - offset(unit));
  // The color follows the phase (or element), even if other series leave the list.
  const series: Series[] = composing
    ? result.request.system.elements
        .map((element, index) => ({
          name: displaySymbol(element),
          values: (amount === "mole" ? phase.x : phase.w)[index] ?? [],
          ...seriesStyle(index),
        }))
        .filter((s) => s.values.some((v) => (v ?? 0) > 0))
    : result.phases.map((p, index) => ({ name: p.name, values: p[amount], ...seriesStyle(index) }));
  const hidden = composing ? hiddenElements : hiddenPhases;
  const yLabel = composing ? `${basis} fraction in ${phase.name}` : `${basis} fraction of phase`;

  // For compositions, only the temperatures where the phase exists matter.
  const rows = x
    .map((_, i) => i)
    .filter((i) => !composing || series.some((s) => s.values[i] !== null));

  return (
    <div class={state.result_stale ? "pcw-result pcw-stale" : "pcw-result"}>
      <Warnings warnings={result.warnings} />
      <div class="pcw-row pcw-between">
        <b>{alloyTitle(result.request)}</b>
        <span class="pcw-hint">
          {x.length} points in {result.elapsed.toFixed(1)} s
        </span>
      </div>
      <Tabs<View>
        items={[
          ["amounts", "Phase amounts"],
          ["composition", "Phase compositions"],
          ["custom", "Custom plot"],
        ]}
        active={view}
        onChange={setView}
      />
      {view === "custom" ? (
        <CustomPlot state={state} send={send} result={result} plot={props.plot} />
      ) : (
        <>
          <div class="pcw-row">
            {composing && (
              <Select
                label="Phase"
                value={phase.name}
                options={result.phases.map((p) => [p.name, p.name])}
                onChange={setChosen}
              />
            )}
            <BasisSwitches send={send} amount={amount} unit={unit} onUnit={setUnit} />
            <label>
              <input type="checkbox" checked={logScale} onChange={() => setLogScale(!logScale)} />
              Log scale
            </label>
          </div>

          <PhaseChart
            x={x}
            series={series}
            hidden={hidden}
            logScale={logScale}
            fitY={composing}
            keepZeros={composing}
            xLabel={`Temperature (${degrees(unit)})`}
            yLabel={yLabel}
            formatX={(t) => `${t.toFixed(1)} ${degrees(unit)}`}
          />
          <Legend
            series={series}
            hidden={hidden}
            onChange={composing ? setHiddenElements : setHiddenPhases}
          />

          {!composing && result.transitions.length > 0 && (
            <Group title="Transitions">
              <div class="pcw-scrolltable">
                <table class="pcw-table">
                  <thead>
                    <tr>
                      <th>Temperature ({degrees(unit)})</th>
                      <th>Appears on heating</th>
                      <th>Disappears on heating</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.transitions.map((t, i) => (
                      <tr key={i}>
                        <td>{(t.temperature - offset(unit)).toFixed(1)}</td>
                        <td>{t.appears.join(", ") || "-"}</td>
                        <td>{t.disappears.join(", ") || "-"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Group>
          )}

          <DataSection
            filename={composing ? `composition_${phase.name}_${amount}.csv` : `phases_${amount}.csv`}
            columns={[
              { label: `T (${degrees(unit)})`, values: x, format: (t) => t.toFixed(2) },
              ...series.map((s) => ({ label: s.name, values: s.values })),
            ]}
            rows={rows}
            python={composing ? `widget.plot(phase="${phase.name}")` : "widget.plot()"}
          />
        </>
      )}
    </div>
  );
}
