import { Empty, Group, IssueList, Select, TextField } from "./components";
import { CompositionTable } from "./composition-table";
import { displaySymbol } from "./elements";
import type { Send, State } from "./types";

export const COMPOSITION_UNITS: Record<string, { label: string; suffix: string }> = {
  mass_percent: { label: "Mass percent", suffix: "mass %" },
  mole_percent: { label: "Mole percent", suffix: "mol %" },
  mass_fraction: { label: "Mass fraction", suffix: "w" },
  mole_fraction: { label: "Mole fraction", suffix: "x" },
};

const temperatureSymbol = (unit: string) => (unit === "C" ? "°C" : "K");

export function AnalysisView({ state, send }: { state: State; send: Send }) {
  if (!state.elements.length) {
    return <Empty>Define the system (at least one element) before the analysis.</Empty>;
  }
  const draft = state.analysis;
  const update = (patch: Record<string, unknown>) => send("update_analysis", patch);
  const invalid = (field: string) => state.analysis_issues.some((i) => i.field === field);
  const unit = COMPOSITION_UNITS[draft.composition_unit];
  const degrees = temperatureSymbol(draft.temperature_unit);
  const diagram = draft.kind === "binary" || draft.kind === "ternary";

  const numbers = [draft.start, draft.stop, draft.step].map((v) => Number(v.replace(",", ".")));
  const [start, stop, step] = numbers;
  const points = step > 0 && stop > start ? Math.floor((stop - start) / step + 1e-9) + 1 : null;

  return (
    <div>
      <Select
        label="Analysis type"
        value={draft.kind}
        options={[
          ["one_axis", "One Axis: phase amounts as a function of temperature"],
          ["scheil", "Scheil: solidification without diffusion in the solid"],
          ["binary", "Binary phase diagram"],
          ["ternary", "Ternary phase diagram: isothermal section"],
          ["isopleth", "Material to material: section between two compositions"],
        ]}
        onChange={(value) => update({ kind: value })}
      />

      {draft.kind === "isopleth" ? (
        <IsoplethSettings state={state} send={send} invalid={invalid} />
      ) : diagram ? (
        <DiagramSettings state={state} send={send} invalid={invalid} />
      ) : (
        <>
          <Group title="Composition (constant)">
            <Select
              label="Unit"
              value={draft.composition_unit}
              options={Object.entries(COMPOSITION_UNITS).map(([key, u]) => [key, u.label])}
              onChange={(value) => update({ composition_unit: value })}
            />
            <CompositionTable state={state} send={send} suffix={unit.suffix} invalid={invalid} />
          </Group>

          {draft.kind === "scheil" ? (
            <ScheilSettings state={state} send={send} invalid={invalid} />
          ) : (
            <>
              <Group title="Axis: temperature">
                <div class="pcw-grid">
                  <Select
                    label="Unit"
                    value={draft.temperature_unit}
                    options={[
                      ["C", "°C"],
                      ["K", "K"],
                    ]}
                    onChange={(value) => update({ temperature_unit: value })}
                  />
                  {(
                    [
                      ["start", "Minimum"],
                      ["stop", "Maximum"],
                      ["step", "Step"],
                    ] as const
                  ).map(([field, label]) => (
                    <TextField
                      key={field}
                      label={label}
                      suffix={degrees}
                      numeric
                      value={draft[field]}
                      invalid={invalid(field)}
                      onCommit={(text) => update({ [field]: text })}
                    />
                  ))}
                </div>
                {points !== null && <p class="pcw-hint">About {points} points on the axis.</p>}
              </Group>

              <Group title="Conditions">
                <div class="pcw-grid">
                  <TextField
                    label="Pressure"
                    suffix="Pa"
                    numeric
                    value={draft.pressure}
                    invalid={invalid("pressure")}
                    onCommit={(text) => update({ pressure: text })}
                  />
                </div>
                <label>
                  <input
                    type="checkbox"
                    checked={draft.check_stability}
                    onChange={(event) => update({ check_stability: event.currentTarget.checked })}
                  />
                  Check for metastable equilibria (slower)
                </label>
                <p class="pcw-hint">
                  Recalculates sample points independently and warns about a lower energy.
                </p>
              </Group>
            </>
          )}
        </>
      )}

      {/* What prevents the calculation, whether from the system or the analysis. */}
      <IssueList
        issues={[...state.system_issues, ...state.analysis_issues].filter(
          (a, i, all) => all.findIndex((b) => b.field === a.field) === i,
        )}
      />
    </div>
  );
}

function DiagramSettings(props: { state: State; send: Send; invalid: (field: string) => boolean }) {
  const { state, send, invalid } = props;
  const draft = state.analysis;
  const update = (patch: Record<string, unknown>) => send("update_analysis", patch);
  const ternary = draft.kind === "ternary";
  const degrees = temperatureSymbol(draft.temperature_unit);
  const [x, y] = state.axis_elements;
  const options: [string, string][] = state.elements.map((el) => [el, displaySymbol(el)]);
  const other = state.elements.find((el) => el !== x && (!ternary || el !== y));
  const field = (
    name: "start" | "stop" | "step" | "isotherm" | "composition_step" | "pressure",
    label: string,
    suffix: string,
  ) => (
    <TextField
      label={label}
      suffix={suffix}
      numeric
      value={draft[name]}
      invalid={invalid(name)}
      onCommit={(text) => update({ [name]: text })}
    />
  );

  return (
    <>
      <Group title="Composition axes">
        <div class="pcw-grid">
          <Select
            label={ternary ? "Bottom-right corner" : "Element on the x axis"}
            value={x}
            options={options}
            onChange={(value) => update({ x_element: value })}
          />
          {ternary && (
            <Select
              label="Top corner"
              value={y}
              options={options.filter(([el]) => el !== x)}
              onChange={(value) => update({ y_element: value })}
            />
          )}
          {field("composition_step", "Composition step", "mol %")}
        </div>
        {ternary && other && <p class="pcw-hint">Bottom-left corner: {displaySymbol(other)}.</p>}
      </Group>
      <Group title="Temperature">
        <div class="pcw-grid">
          <Select
            label="Unit"
            value={draft.temperature_unit}
            options={[
              ["C", "°C"],
              ["K", "K"],
            ]}
            onChange={(value) => update({ temperature_unit: value })}
          />
          {ternary ? (
            field("isotherm", "Temperature of the section", degrees)
          ) : (
            <>
              {field("start", "Minimum", degrees)}
              {field("stop", "Maximum", degrees)}
              {field("step", "Step", degrees)}
            </>
          )}
        </div>
      </Group>
      <Group title="Conditions">
        <div class="pcw-grid">{field("pressure", "Pressure", "Pa")}</div>
      </Group>
      <p class="pcw-hint">
        Diagrams can take from seconds to several minutes, depending on the number of phases.
        Redundant phases slow the mapping and may leave gaps.
      </p>
    </>
  );
}

function IsoplethSettings(props: { state: State; send: Send; invalid: (field: string) => boolean }) {
  const { state, send, invalid } = props;
  const draft = state.analysis;
  const update = (patch: Record<string, unknown>) => send("update_analysis", patch);
  const unit = COMPOSITION_UNITS[draft.composition_unit];
  const degrees = temperatureSymbol(draft.temperature_unit);
  const field = (name: "start" | "stop" | "step" | "composition_step" | "pressure", label: string, suffix: string) => (
    <TextField
      label={label}
      suffix={suffix}
      numeric
      value={draft[name]}
      invalid={invalid(name)}
      onCommit={(text) => update({ [name]: text })}
    />
  );
  return (
    <>
      <Select
        label="Composition unit"
        value={draft.composition_unit}
        options={Object.entries(COMPOSITION_UNITS).map(([key, u]) => [key, u.label])}
        onChange={(value) => update({ composition_unit: value })}
      />
      {(["a", "b"] as const).map((side) => (
        <Group key={side} title={`Material ${side.toUpperCase()}`}>
          <CompositionTable state={state} send={send} suffix={unit.suffix} invalid={invalid} material={side} />
        </Group>
      ))}
      <Group title="Axes">
        <div class="pcw-grid">
          <Select
            label="Temperature unit"
            value={draft.temperature_unit}
            options={[
              ["C", "°C"],
              ["K", "K"],
            ]}
            onChange={(value) => update({ temperature_unit: value })}
          />
          {field("start", "Minimum", degrees)}
          {field("stop", "Maximum", degrees)}
          {field("step", "Step", degrees)}
          {field("composition_step", "Material B step", "%")}
        </div>
      </Group>
      <Group title="Conditions">
        <div class="pcw-grid">{field("pressure", "Pressure", "Pa")}</div>
      </Group>
      <p class="pcw-hint">
        The horizontal axis goes from material A to material B. Elements you leave blank are
        absent from that material. It can take from seconds to several minutes.
      </p>
    </>
  );
}

function ScheilSettings(props: { state: State; send: Send; invalid: (field: string) => boolean }) {
  const { state, send, invalid } = props;
  const draft = state.analysis;
  const update = (patch: Record<string, unknown>) => send("update_analysis", patch);
  const liquids = state.selected_phases.includes(state.liquid_phase)
    ? state.selected_phases
    : ["", ...state.selected_phases];
  return (
    <Group title="Solidification">
      <div class="pcw-grid">
        <Select
          label="Liquid phase"
          value={state.liquid_phase}
          options={liquids.map((name) => [name, name || "(none)"])}
          onChange={(value) => update({ liquid_phase: value })}
        />
        <TextField
          label="Temperature step"
          suffix="K"
          numeric
          value={draft.scheil_step}
          invalid={invalid("scheil_step")}
          onCommit={(text) => update({ scheil_step: text })}
        />
        <TextField
          label="Stop when liquid is below"
          suffix="%"
          numeric
          value={draft.stop_liquid}
          invalid={invalid("stop_liquid")}
          onCommit={(text) => update({ stop_liquid: text })}
        />
        <Select
          label="Temperature in results"
          value={draft.temperature_unit}
          options={[
            ["C", "°C"],
            ["K", "K"],
          ]}
          onChange={(value) => update({ temperature_unit: value })}
        />
      </div>
      <label>
        <input
          type="checkbox"
          checked={draft.compare_equilibrium}
          onChange={(event) => update({ compare_equilibrium: event.currentTarget.checked })}
        />
        Also calculate the equilibrium solidification, for comparison
      </label>
      <p class="pcw-hint">
        The liquidus is found automatically. Pressure fixed at 101325 Pa. Larger steps
        compute faster, with less precision.
      </p>
    </Group>
  );
}
