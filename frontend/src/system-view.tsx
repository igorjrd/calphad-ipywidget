import { useState } from "preact/hooks";

import { Empty, Tabs } from "./components";
import { ElementsView } from "./elements-view";
import type { Phase, Send, State } from "./types";

type Section = "elements" | "species" | "phases" | "description";

export function SystemView({ state, send }: { state: State; send: Send }) {
  const [section, setSection] = useState<Section>("elements");
  const [filter, setFilter] = useState("");

  if (!state.database) {
    return <Empty>Load a database to define the system.</Empty>;
  }
  return (
    <div>
      <Tabs<Section>
        items={[
          ["elements", "Elements"],
          ["species", "Species"],
          ["phases", "Phases and constitution"],
          ["description", "Description"],
        ]}
        active={section}
        onChange={setSection}
      />
      {section === "elements" && <ElementsView state={state} send={send} />}
      {section === "species" && <SpeciesView state={state} />}
      {section === "phases" && (
        <PhasesView state={state} send={send} filter={filter} onFilter={setFilter} />
      )}
      {section === "description" && <DescriptionView state={state} />}
    </div>
  );
}

function SpeciesView({ state }: { state: State }) {
  if (!state.elements.length) return <Empty>Select elements to see the species.</Empty>;
  return (
    <div class="pcw-panel">
      <table class="pcw-table">
        <thead>
          <tr>
            <th>Species</th>
            <th>Composition</th>
            <th>Charge</th>
          </tr>
        </thead>
        <tbody>
          {state.species.map((species) => (
            <tr key={species.name}>
              <td>{species.name}</td>
              <td>
                {Object.entries(species.constituents)
                  .map(([element, amount]) => `${element}: ${amount}`)
                  .join(", ") || "-"}
              </td>
              <td>{species.charge}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PhasesView(props: {
  state: State;
  send: Send;
  filter: string;
  onFilter: (value: string) => void;
}) {
  const { state, send } = props;
  if (!state.elements.length) return <Empty>Select elements to see the phases.</Empty>;

  const query = props.filter.trim().toUpperCase();
  const visible = state.phases.filter((phase) => phase.name.includes(query));
  const setVisible = (included: boolean) =>
    send("set_phases", { names: visible.map((phase) => phase.name), included });

  return (
    <div>
      <div class="pcw-row pcw-between">
        <input
          type="search"
          aria-label="Filter phases"
          placeholder="Filter phases"
          value={props.filter}
          onInput={(event) => props.onFilter(event.currentTarget.value)}
        />
        <div class="pcw-row">
          <span class="pcw-hint">
            {state.selected_phases.length} of {state.phases.length} phases in the calculation
          </span>
          <button type="button" class="pcw-link" onClick={() => setVisible(true)}>
            Check {query ? "filtered" : "all"}
          </button>
          <button type="button" class="pcw-link" onClick={() => setVisible(false)}>
            Uncheck {query ? "filtered" : "all"}
          </button>
        </div>
      </div>
      <div class="pcw-panel">
        <table class="pcw-table">
          <thead>
            <tr>
              <th>Phase</th>
              <th title="Active constituents of each sublattice (site ratio)">
                Constitution
              </th>
            </tr>
          </thead>
          <tbody>
            {visible.map((phase) => (
              <PhaseRow key={phase.name} phase={phase} send={send} />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function PhaseRow({ phase, send }: { phase: Phase; send: Send }) {
  let note: string | null = phase.problem;
  if (!note && phase.covered) {
    note = `Already represented by the ordered model ${phase.ordered_partner}`;
  } else if (!note && phase.disordered_partner) {
    note = `Order/disorder with ${phase.disordered_partner}`;
  }
  return (
    <tr class={phase.included && !phase.covered ? "" : "pcw-off"}>
      <td>
        <label>
          <input
            type="checkbox"
            checked={phase.included}
            disabled={!!phase.problem}
            onChange={(event) =>
              send("set_phases", { names: [phase.name], included: event.currentTarget.checked })
            }
          />
          <b>{phase.name}</b>
        </label>
        {note && <small>{note}</small>}
      </td>
      <td>
        {phase.constituents.map((sublattice, index) => (
          <span key={index} class="pcw-sublattice">
            ({sublattice.join(", ")})<sub>{phase.site_ratios[index]}</sub>
          </span>
        ))}
      </td>
    </tr>
  );
}

function DescriptionView({ state }: { state: State }) {
  const database = state.database!;
  return (
    <div class="pcw-panel">
      <dl class="pcw-summary">
        <dt>Source</dt>
        <dd>{database.origin}</dd>
        <dt>Contents</dt>
        <dd>
          {database.elements.length} elements, {database.species_count} species,{" "}
          {database.phase_count} phases
        </dd>
      </dl>
      {database.description && <pre>{database.description}</pre>}
      {database.references.length > 0 && (
        <details>
          <summary>Data sources ({database.references.length})</summary>
          <dl class="pcw-summary">
            {database.references.map(([key, text]) => [
              <dt key={`k${key}`}>{key}</dt>,
              <dd key={`v${key}`}>{text}</dd>,
            ])}
          </dl>
        </details>
      )}
    </div>
  );
}
