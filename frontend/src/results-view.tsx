import { Empty } from "./components";
import { DiagramPanel } from "./diagram-panel";
import { displaySymbol } from "./elements";
import { IsoplethPanel, materialName } from "./isopleth-panel";
import { ResultPanel } from "./result-panel";
import { ScheilPanel } from "./scheil-panel";
import { isDiagram, isIsopleth, isScheil, type PlotData, type Result, type Send, type State } from "./types";

const round = (value: number) => Number(value.toPrecision(8));

export function ResultsView(props: {
  state: State;
  send: Send;
  result: Result | null;
  plot: PlotData | null;
}) {
  const { state, send, result } = props;
  if (!result) return <Empty>Calculate on the Analysis tab to see the results.</Empty>;
  return (
    <div>
      {state.result_stale && (
        <p class="pcw-notice" role="status">
          This result is from the previous calculation: the system or the analysis changed.
          Recalculate on the Analysis tab.
        </p>
      )}
      <Summary result={result} />
      {isIsopleth(result) ? (
        <IsoplethPanel state={state} result={result} />
      ) : isDiagram(result) ? (
        <DiagramPanel state={state} send={send} result={result} />
      ) : isScheil(result) ? (
        <ScheilPanel state={state} send={send} result={result} />
      ) : (
        <ResultPanel state={state} send={send} result={result} plot={props.plot} />
      )}
    </div>
  );
}

/** Conditions under which the displayed result was calculated. */
function Summary({ result }: { result: Result }) {
  const { system, analysis } = result.request;
  let kind = "Scheil";
  let conditions: [string, string][] = [
    ["Liquid phase", analysis.liquid_phase ?? ""],
    ["Step", `${analysis.step} K`],
    ["Final liquid", `${round((analysis.stop_liquid ?? 0) * 100)} %`],
  ];
  if (analysis.kind === "isopleth") {
    const { start, stop, step } = analysis.axis!;
    kind = "Material to material";
    conditions = [
      ["Material A", materialName(result.request, "a")],
      ["Material B", materialName(result.request, "b")],
      ["Temperature", `${round(start - 273.15)} to ${round(stop - 273.15)} °C, step ${round(step)} K`],
      ["Material B step", `${round(analysis.composition_step! * 100)} %`],
    ];
  } else if (analysis.kind === "binary" || analysis.kind === "ternary") {
    kind = analysis.kind === "binary" ? "Binary diagram" : "Isothermal section";
    const at = (kelvin: number) => `${round(kelvin - 273.15)} °C (${round(kelvin)} K)`;
    conditions = [
      ["Temperature", analysis.axis ? `${at(analysis.axis.start)} to ${at(analysis.axis.stop)}, step ${round(analysis.axis.step)} K` : at(analysis.temperature!)],
      ["Composition step", `${round(analysis.composition_step! * 100)} mol %`],
    ];
  } else if (analysis.axis) {
    const { start, stop, step } = analysis.axis;
    kind = "One Axis";
    conditions = [
      [
        "Temperature",
        `${round(start - 273.15)} to ${round(stop - 273.15)} °C (${round(start)} to ${round(stop)} K), step ${round(step)} K`,
      ],
    ];
  }
  return (
    <details class="pcw-details">
      <summary>
        Calculation conditions ({kind}): {system.elements.map(displaySymbol).join("-")},{" "}
        {system.phases.length} phases
      </summary>
      <dl class="pcw-summary">
        <dt>Database</dt>
        <dd>{system.database}</dd>
        <dt>Components</dt>
        <dd>{system.components.map(displaySymbol).join(", ")}</dd>
        <dt>Phases ({system.phases.length})</dt>
        <dd>{system.phases.join(", ")}</dd>
        {conditions.map(([label, value]) => (
          <>
            <dt key={label}>{label}</dt>
            <dd>{value}</dd>
          </>
        ))}
        <dt>Pressure</dt>
        <dd>{analysis.pressure} Pa</dd>
      </dl>
    </details>
  );
}
