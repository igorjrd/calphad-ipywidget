/** Free axes over a One Axis result. Expressions are evaluated in Python. */
import { useState } from "preact/hooks";

import { seriesStyle } from "./chart";
import { Select, TextField } from "./components";
import { displaySymbol } from "./elements";
import { DataSection, degrees, Legend, offset, type Unit } from "./result-common";
import type { Curve, PlotData, Send, State, StepResult } from "./types";
import { type Limits, XYChart } from "./xy-chart";

/** Ready-made choices of y expressions for the phases and elements of a result. */
function presets(result: StepResult): [string, string][] {
  const phases = result.phases.map((p) => p.name);
  const elements = result.request.system.elements;
  const perPhase = (name: string) => phases.map((phase) => `${name}(${phase})`).join("; ");
  const perElement = (name: string) => elements.map((el) => `${name}(${el})`).join("; ");
  return [
    ["H", "Enthalpy (J/mol)"],
    ["CP", "Heat capacity (J/(mol·K))"],
    ["S", "Entropy (J/(mol·K))"],
    ["G", "Gibbs energy (J/mol)"],
    ["H/M", "Enthalpy (J/g)"],
    ["CP/M", "Heat capacity (J/(g·K))"],
    [perPhase("NP"), "Mole fraction of each phase"],
    [perPhase("H"), "Enthalpy of each phase"],
    [perElement("MU"), "Chemical potentials"],
    [perElement("AC"), "Activities"],
  ];
}

export function CustomPlot(props: {
  state: State;
  send: Send;
  result: StepResult;
  plot: PlotData | null;
}) {
  const { state, send, result, plot } = props;
  const [unit, setUnit] = useState<Unit>(state.analysis.temperature_unit as Unit);
  const [logScale, setLogScale] = useState(false);
  const [limits, setLimits] = useState<Limits>({ xMin: "", xMax: "", yMin: "", yMax: "" });
  const [hidden, setHidden] = useState<Set<string>>(new Set());

  const x = plot?.x ?? null;
  const isT = (curve: Curve) => curve.name === "T";
  const shown = (curve: Curve) =>
    isT(curve) ? curve.values.map((v) => (v === null ? null : v - offset(unit))) : curve.values;
  const title = (curve: Curve) => {
    const label = curve.label.replace(/\b(of|in) ([A-Z]{1,2})\b/g, (_, word, el) =>
      result.request.system.elements.includes(el) ? `${word} ${displaySymbol(el)}` : `${word} ${el}`,
    );
    const symbol = isT(curve) ? degrees(unit) : curve.unit;
    return symbol ? `${label} (${symbol})` : label;
  };

  const series = (plot?.series ?? []).map((curve, index) => ({
    name: curve.name,
    values: shown(curve),
    ...seriesStyle(index),
  }));
  const units = [...new Set((plot?.series ?? []).map((c) => (isT(c) ? degrees(unit) : c.unit)))];
  const yLabel =
    plot?.series.length === 1 ? title(plot.series[0]) : units.length === 1 ? units[0] || "Value" : "Value";
  const xValues = x ? shown(x) : [];
  const options = presets(result);
  const current = state.plot.y.join("; ");

  const limit = (key: keyof Limits, label: string) => (
    <TextField
      label={label}
      numeric
      value={limits[key]}
      onCommit={(value) => setLimits({ ...limits, [key]: value })}
    />
  );

  return (
    <div class="pcw-custom">
      <div class="pcw-row">
        <Select
          label="Ready-made y axes"
          value={options.some(([key]) => key === current) ? current : ""}
          options={[["", "Choose..."], ...options]}
          onChange={(value) => value && send("set_plot", { y: value })}
        />
      </div>
      <div class="pcw-axes">
        <TextField
          label="X axis"
          list="pcw-variables"
          value={state.plot.x}
          onCommit={(value) => send("set_plot", { x: value })}
        />
        <TextField
          label="Y axis (separate curves with ;)"
          value={current}
          onCommit={(value) => send("set_plot", { y: value })}
        />
      </div>
      <datalist id="pcw-variables">
        {(plot?.variables ?? []).map((name) => (
          <option key={name} value={name} />
        ))}
      </datalist>
      <details>
        <summary>Variables and expressions</summary>
        <p class="pcw-hint">
          Combine variables with + - * / **, parentheses and ln, log10, exp, sqrt, abs, min, max.
          T is in K inside expressions, TC in °C. Energies are per mole of atoms; divide by M for
          per gram. Examples: <code>X(PHASE,EL)/X(EL)</code>, <code>H/M</code>.
        </p>
        <p class="pcw-variables">{(plot?.variables ?? []).join("  ")}</p>
      </details>

      {plot && plot.errors.length > 0 && (
        <ul class="pcw-warnings" role="alert">
          {plot.errors.map((error) => (
            <li key={error}>{error}</li>
          ))}
        </ul>
      )}
      {units.length > 1 && (
        <p class="pcw-hint">These curves have different units and share one axis.</p>
      )}

      <div class="pcw-row">
        <label>
          <input type="checkbox" checked={logScale} onChange={() => setLogScale(!logScale)} />
          Log scale on y
        </label>
        {[x, ...(plot?.series ?? [])].some((c) => c && isT(c)) && (
          <Select
            label="Temperature unit"
            value={unit}
            options={[
              ["C", "°C"],
              ["K", "K"],
            ]}
            onChange={(value) => setUnit(value as Unit)}
          />
        )}
      </div>

      {x && series.length > 0 ? (
        <>
          <XYChart
            x={xValues}
            series={series}
            hidden={hidden}
            logScale={logScale}
            limits={limits}
            xLabel={title(x)}
            yLabel={yLabel}
            xName={x.name}
          />
          {series.length > 1 && <Legend series={series} hidden={hidden} onChange={setHidden} />}
          <details>
            <summary>Axis limits</summary>
            <div class="pcw-limits">
              {limit("xMin", "x minimum")}
              {limit("xMax", "x maximum")}
              {limit("yMin", "y minimum")}
              {limit("yMax", "y maximum")}
            </div>
          </details>
          <DataSection
            filename="custom_plot.csv"
            columns={[
              { label: isT(x) ? `T (${degrees(unit)})` : x.name, values: xValues },
              ...series
                .filter((s) => s.name !== x.name)
                .map((s) => ({ label: s.name, values: s.values })),
            ]}
            rows={result.temperatures.map((_, i) => i)}
            python={`widget.plot(x="${x.name}", y=${JSON.stringify(series.map((s) => s.name))})`}
          />
        </>
      ) : (
        <p class="pcw-hint">Nothing to plot: check the expressions above.</p>
      )}
    </div>
  );
}
