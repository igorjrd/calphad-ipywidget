/** Results of a solidification: curve, phase amounts and compositions. */
import { useState } from "preact/hooks";

import { PhaseChart, type Series, seriesStyle } from "./chart";
import { Group, Select, Tabs } from "./components";
import { displaySymbol } from "./elements";
import { regionColor, regionOf, SolidificationChart } from "./solidification-chart";
import {
  type Amount,
  alloyTitle,
  BasisSwitches,
  basisName,
  type Column,
  DataSection,
  degrees,
  Legend,
  offset,
  type Unit,
  Warnings,
} from "./result-common";
import type { PhaseSeries, Region, ScheilResult, Send, SolidificationPath, State } from "./types";

type View = "curve" | "amounts" | "composition";
type Method = "scheil" | "equilibrium";
type Abscissa = "temperature" | "solid";

const METHODS: [Method, string][] = [
  ["scheil", "Scheil"],
  ["equilibrium", "Equilibrium"],
];

/** Solid fraction of the alloy at each step. */
const solidOf = (path: SolidificationPath, amount: Amount) =>
  path.phases.find((p) => p.name === path.liquid)![amount].map((v) => 1 - v);

export function ScheilPanel(props: { state: State; send: Send; result: ScheilResult }) {
  const { state, send, result } = props;
  const amount = state.analysis.phase_amount as Amount;
  const [unit, setUnit] = useState<Unit>(state.analysis.temperature_unit as Unit);
  const [view, setView] = useState<View>("curve");
  const [chosenMethod, setMethod] = useState<Method>("scheil");
  const [abscissa, setAbscissa] = useState<Abscissa>("temperature");
  const [chosen, setChosen] = useState("");
  const [logScale, setLogScale] = useState(false);
  const [showEquilibrium, setShowEquilibrium] = useState(true);
  const [transitionLines, setTransitionLines] = useState(false);
  const [highlight, setHighlight] = useState<number | null>(null);
  const [hiddenPhases, setHiddenPhases] = useState<Set<string>>(new Set());
  const [hiddenElements, setHiddenElements] = useState<Set<string>>(new Set());

  const method: Method = result.equilibrium ? chosenMethod : "scheil";
  const path = method === "scheil" ? result.scheil : result.equilibrium!;
  const celsius = (kelvin: number) => kelvin - offset(unit);
  const temperature = (kelvin: number) => `${celsius(kelvin).toFixed(1)} ${degrees(unit)}`;
  const basis = basisName(amount);
  const end = (p: SolidificationPath) => p.temperatures[p.temperatures.length - 1];

  // Solid phases of both paths; the color follows the name.
  const names = [
    ...new Set(
      [result.scheil, result.equilibrium].flatMap((p) => p?.phases.map((s) => s.name) ?? []),
    ),
  ];
  const phase: PhaseSeries =
    path.phases.find((p) => p.name === chosen) ??
    path.phases.find((p) => p.name === path.liquid)!;

  const temperatures = path.temperatures.map(celsius);
  const solid = solidOf(path, amount);
  const bySolid = abscissa === "solid";

  let x = bySolid ? solid : temperatures;
  let series: Series[];
  let yLabel: string;
  let hidden = hiddenPhases;
  let setHidden = setHiddenPhases;
  if (view === "curve") {
    series = [];
    yLabel = "";
  } else if (view === "amounts") {
    series = path.phases.map((p) => ({
      name: p.name,
      values: p[amount],
      ...seriesStyle(names.indexOf(p.name)),
    }));
    yLabel = `${basis} fraction of alloy`;
  } else {
    series = result.request.system.elements
      .map((element, index) => ({
        name: displaySymbol(element),
        values: (amount === "mole" ? phase.x : phase.w)[index],
        ...seriesStyle(index),
      }))
      .filter((s) => s.values.some((v) => (v ?? 0) > 0));
    yLabel = `${basis} fraction in ${phase.name}`;
    [hidden, setHidden] = [hiddenElements, setHiddenElements];
  }

  const curve = view === "curve";
  const xLabel = bySolid ? `${basis} fraction of solid` : `Temperature (${degrees(unit)})`;

  const scheilCurve = {
    solid: solidOf(result.scheil, amount),
    temperature: result.scheil.temperatures.map(celsius),
  };
  const equilibriumCurve = result.equilibrium && {
    solid: solidOf(result.equilibrium, amount),
    temperature: result.equilibrium.temperatures.map(celsius),
  };
  const regions = result.scheil.regions;

  // The two methods have different steps: on the curve, each one takes its own rows.
  const twoDecimals = (t: number) => t.toFixed(2);
  const blank = (count: number) => new Array<null>(count).fill(null);
  const own = scheilCurve.solid.length;
  const other = equilibriumCurve?.solid.length ?? 0;
  const columns: Column[] = curve
    ? [
        {
          label: `Solid (${basis.toLowerCase()})`,
          values: [...scheilCurve.solid, ...(equilibriumCurve?.solid ?? [])],
        },
        {
          label: `T Scheil (${degrees(unit)})`,
          values: [...scheilCurve.temperature, ...blank(other)],
          format: twoDecimals,
        },
        {
          label: "Region",
          values: [...scheilCurve.solid.map((_, i) => regionOf(regions, i) + 1), ...blank(other)],
          format: String,
        },
        ...(equilibriumCurve
          ? [
              {
                label: `T equilibrium (${degrees(unit)})`,
                values: [...blank(own), ...equilibriumCurve.temperature],
                format: twoDecimals,
              },
            ]
          : []),
      ]
    : [
        { label: `T (${degrees(unit)})`, values: temperatures, format: twoDecimals },
        { label: `Solid (${basis.toLowerCase()})`, values: solid },
        ...series.map((s) => ({ label: s.name, values: s.values })),
      ];

  const length = curve ? own + other : x.length;
  const rows = Array.from({ length }, (_, i) => i).filter(
    (i) => view !== "composition" || series.some((s) => s.values[i] !== null),
  );

  const python = curve
    ? "widget.plot()"
    : `widget.plot(${view === "composition" ? `phase="${phase.name}"` : 'view="phases"'}${
        method === "equilibrium" ? ', method="equilibrium"' : ""
      })`;

  return (
    <div class={state.result_stale ? "pcw-result pcw-stale" : "pcw-result"}>
      <Warnings warnings={result.warnings} />
      <div class="pcw-row pcw-between">
        <b>{alloyTitle(result.request)}</b>
        <span class="pcw-hint">
          {result.scheil.temperatures.length} steps in {result.elapsed.toFixed(1)} s
        </span>
      </div>
      <dl class="pcw-summary">
        <dt>Liquidus</dt>
        <dd>{temperature(result.liquidus)}</dd>
        <dt>End of solidification (Scheil)</dt>
        <dd>
          {temperature(end(result.scheil))} (range of{" "}
          {(result.liquidus - end(result.scheil)).toFixed(1)} K)
        </dd>
        {result.equilibrium && (
          <>
            <dt>Solidus (equilibrium)</dt>
            <dd>
              {temperature(end(result.equilibrium))} (range of{" "}
              {(result.liquidus - end(result.equilibrium)).toFixed(1)} K)
            </dd>
          </>
        )}
      </dl>
      <Tabs<View>
        items={[
          ["curve", "Phases on solidification"],
          ["amounts", "Phase amounts"],
          ["composition", "Phase compositions"],
        ]}
        active={view}
        onChange={setView}
      />
      <div class="pcw-row">
        {!curve && result.equilibrium && (
          <Tabs<Method> className="pcw-switch" items={METHODS} active={method} onChange={setMethod} />
        )}
        {view === "composition" && (
          <Select
            label="Phase"
            value={phase.name}
            options={path.phases.map((p) => [p.name, p.name])}
            onChange={setChosen}
          />
        )}
        <BasisSwitches send={send} amount={amount} unit={unit} onUnit={setUnit} />
        {!curve && (
          <>
            <Tabs<Abscissa>
              className="pcw-switch"
              items={[
                ["temperature", "x: temperature"],
                ["solid", "x: solid fraction"],
              ]}
              active={abscissa}
              onChange={setAbscissa}
            />
            <label>
              <input type="checkbox" checked={logScale} onChange={() => setLogScale(!logScale)} />
              Log scale
            </label>
          </>
        )}
      </div>

      {curve ? (
        <>
          <div class="pcw-row">
            {equilibriumCurve && (
              <label>
                <input
                  type="checkbox"
                  checked={showEquilibrium}
                  onChange={() => setShowEquilibrium(!showEquilibrium)}
                />
                Equilibrium (dotted)
              </label>
            )}
            <label>
              <input
                type="checkbox"
                checked={transitionLines}
                onChange={() => setTransitionLines(!transitionLines)}
              />
              Lines at transition temperatures
            </label>
          </div>
          <SolidificationChart
            curve={scheilCurve}
            regions={regions}
            equilibrium={showEquilibrium ? equilibriumCurve : null}
            transitionLines={transitionLines}
            highlight={highlight}
            unit={degrees(unit)}
            xLabel={`${basis} fraction of solid`}
          />
          <RegionTable
            regions={regions}
            curve={scheilCurve}
            unit={degrees(unit)}
            highlight={highlight}
            onHighlight={setHighlight}
          />
        </>
      ) : (
        <>
          <PhaseChart
            x={x}
            series={series}
            hidden={hidden}
            logScale={logScale}
            fitY={view === "composition"}
            keepZeros={view === "composition"}
            formatX={(v) =>
              bySolid ? `Solid: ${v.toFixed(4)}` : `${v.toFixed(1)} ${degrees(unit)}`
            }
            xLabel={xLabel}
            yLabel={yLabel}
          />
          <Legend series={series} hidden={hidden} onChange={setHidden} />
        </>
      )}
      {view === "composition" && method === "scheil" && phase.name !== path.liquid && (
        <p class="pcw-hint">In Scheil, the composition of a solid is that of the material formed in each step.</p>
      )}

      {curve && <Formation result={result} amount={amount} temperature={temperature} />}

      <DataSection
        filename={
          curve
            ? `scheil_curve_${amount}.csv`
            : `${method}_${view === "composition" ? `composition_${phase.name}` : "phases"}_${amount}.csv`
        }
        columns={columns}
        rows={rows}
        python={python}
      />
    </div>
  );
}

/** Numbered legend of the plot; hovering highlights the region. */
function RegionTable(props: {
  regions: Region[];
  curve: { solid: number[]; temperature: number[] };
  unit: string;
  highlight: number | null;
  onHighlight: (index: number | null) => void;
}) {
  const { solid, temperature } = props.curve;
  return (
    <div class="pcw-regions">
      <table class="pcw-table">
        <thead>
          <tr>
            <th>No.</th>
            <th>Phases</th>
            <th>Temperature ({props.unit})</th>
            <th>Solid fraction</th>
          </tr>
        </thead>
        <tbody>
          {props.regions.map((region, index) => (
            <tr
              key={index}
              tabIndex={0}
              class={props.highlight === index ? "pcw-balance-row" : ""}
              onMouseEnter={() => props.onHighlight(index)}
              onMouseLeave={() => props.onHighlight(null)}
              onFocus={() => props.onHighlight(index)}
              onBlur={() => props.onHighlight(null)}
            >
              <td>
                <i style={`border-color:${regionColor(index)}`} />
                {index + 1}
              </td>
              <td>{region.phases.join(", ")}</td>
              <td>
                {temperature[region.start].toFixed(1)} → {temperature[region.end].toFixed(1)}
              </td>
              <td>
                {solid[region.start].toFixed(3)} → {solid[region.end].toFixed(3)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** When each solid starts to form and how much of it there is at the end. */
function Formation(props: {
  result: ScheilResult;
  amount: Amount;
  temperature: (kelvin: number) => string;
}) {
  const { result, amount, temperature } = props;
  const paths = [result.scheil, result.equilibrium].filter((p): p is SolidificationPath => !!p);
  const solids = [
    ...new Set(paths.flatMap((p) => p.phases.map((s) => s.name).filter((n) => n !== p.liquid))),
  ];
  const describe = (path: SolidificationPath, name: string) => {
    const series = path.phases.find((p) => p.name === name);
    if (!series) return ["-", "-"];
    const first = series.mole.findIndex((v) => v > 1e-8);
    return [temperature(path.temperatures[first]), series[amount][series[amount].length - 1].toFixed(4)];
  };
  return (
    <Group title="Solid phases">
      <div class="pcw-scrolltable">
        <table class="pcw-table">
          <thead>
            <tr>
              <th>Phase</th>
              <th>Appears (Scheil)</th>
              <th>Final {basisName(amount).toLowerCase()} fraction</th>
              {result.equilibrium && (
                <>
                  <th>Appears (equilibrium)</th>
                  <th>{basisName(amount)} fraction at solidus</th>
                </>
              )}
            </tr>
          </thead>
          <tbody>
            {solids.map((name) => (
              <tr key={name}>
                <td>{name}</td>
                {paths.flatMap((path) =>
                  describe(path, name).map((text, i) => <td key={`${path === result.scheil}${i}`}>{text}</td>),
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Group>
  );
}
