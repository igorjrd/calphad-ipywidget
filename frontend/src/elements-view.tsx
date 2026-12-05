import { useState } from "preact/hooks";

import { Tabs } from "./components";
import { ELEMENTS, elementData } from "./elements";
import type { Send, State } from "./types";

type Mode = "table" | "list";

export function ElementsView({ state, send }: { state: State; send: Send }) {
  const [mode, setMode] = useState<Mode>("table");
  const database = state.database!;
  const available = new Set(database.elements);
  const selected = new Set(state.elements);
  const others = database.elements.filter((key) => !elementData(key));

  const cell = (key: string, symbol: string, title: string, style?: string) => (
    <button
      key={key}
      type="button"
      class={selected.has(key) ? "pcw-element pcw-selected" : "pcw-element"}
      style={style}
      title={title}
      aria-pressed={selected.has(key)}
      disabled={!available.has(key)}
      onClick={() => send("toggle_element", { element: key })}
    >
      {symbol}
    </button>
  );

  /** Vacancy and electron: not chosen, only reported. */
  const special = (label: string, present: boolean, title: string) => (
    <span class={present ? "pcw-element pcw-automatic" : "pcw-element pcw-absent"} title={title}>
      {label}
    </span>
  );

  return (
    <div>
      <div class="pcw-row pcw-between">
        <span class="pcw-hint">
          {selected.size} of {available.size} elements selected
        </span>
        <div class="pcw-row">
          <button
            type="button"
            class="pcw-link"
            disabled={!selected.size}
            onClick={() => send("set_elements", { elements: [] })}
          >
            Clear
          </button>
          <Tabs<Mode>
            className="pcw-switch"
            items={[
              ["table", "Periodic table"],
              ["list", "Alphabetical list"],
            ]}
            active={mode}
            onChange={setMode}
          />
        </div>
      </div>

      <div class="pcw-panel">
        <div class="pcw-row pcw-specials">
          {special(
            "VA",
            database.has_vacancy,
            database.has_vacancy
              ? "Vacancy: included automatically"
              : "The database defines no vacancies",
          )}
          {special(
            "/-",
            database.has_electron,
            database.has_electron ? "The database has charged species" : "No electrons",
          )}
          {others.map((key) => cell(key, key, `${key} (database element)`))}
        </div>

        {mode === "table" ? (
          <div class="pcw-scroll">
            <div class="pcw-periodic">
              {ELEMENTS.map((element) =>
                cell(
                  element.key,
                  element.symbol,
                  `${element.z} ${element.name}`,
                  `grid-row:${element.row};grid-column:${element.column}`,
                ),
              )}
              <span class="pcw-series" style="grid-row:6;grid-column:3">
                *
              </span>
              <span class="pcw-series" style="grid-row:7;grid-column:3">
                **
              </span>
              <span class="pcw-series" style="grid-row:9;grid-column:1 / 3">
                * Lanthanides
              </span>
              <span class="pcw-series" style="grid-row:10;grid-column:1 / 3">
                ** Actinides
              </span>
            </div>
          </div>
        ) : (
          <ul class="pcw-list pcw-columns">
            {database.elements.map((key) => (
              <li key={key}>
                <label>
                  <input
                    type="checkbox"
                    checked={selected.has(key)}
                    onChange={() => send("toggle_element", { element: key })}
                  />
                  <b>{elementData(key)?.symbol ?? key}</b>
                  <span>{elementData(key)?.name ?? ""}</span>
                </label>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
