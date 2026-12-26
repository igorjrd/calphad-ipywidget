/** Composition as a vertical list: grows downwards (and scrolls) for alloys with many elements. */
import { useMemo } from "preact/hooks";

import { TextField } from "./components";
import { displaySymbol, elementData } from "./elements";
import type { Send, Side, State } from "./types";

export function CompositionTable(props: {
  state: State;
  send: Send;
  suffix: string;
  invalid: (field: string) => boolean;
  /** Material of a material-to-material analysis; without it, the composition of the alloy. */
  material?: Side;
}) {
  const { state, send, suffix, invalid, material } = props;
  const draft = state.analysis;
  const balance = material ? draft[`balance_${material}`] : draft.balance;
  const field = material ? (`material_${material}` as const) : "composition";
  const balanceField = material ? `balance_${material}` : "balance";
  const composition = draft[field];
  const rest = material ? state.material_balance[material] : state.balance_value;
  const of = material ? ` in material ${material.toUpperCase()}` : "";
  // Each widget instance needs its own radio button group.
  const group = useMemo(() => `pcw-balance-${Math.random().toString(36).slice(2)}`, []);
  const balanceText = rest === null ? "-" : String(Number(rest.toPrecision(8)));

  return (
    <div class="pcw-composition">
      <table class="pcw-table">
        <thead>
          <tr>
            <th>Element</th>
            <th>Amount ({suffix})</th>
            <th class="pcw-center">Balance</th>
          </tr>
        </thead>
        <tbody>
          {state.elements.map((element) => {
            const symbol = displaySymbol(element);
            const isBalance = element === balance;
            return (
              <tr key={element} class={isBalance ? "pcw-balance-row" : ""}>
                <td>
                  <b>{symbol}</b>
                  <span class="pcw-hint">{elementData(element)?.name}</span>
                </td>
                <td>
                  {isBalance ? (
                    <output
                      aria-label={`${symbol} (balance)${of}`}
                      class={invalid(field) ? "pcw-bad" : ""}
                    >
                      {balanceText}
                    </output>
                  ) : (
                    <TextField
                      label={`Amount of ${symbol}${of}`}
                      hideLabel
                      numeric
                      value={composition[element] ?? ""}
                      invalid={invalid(`${field}.${element}`) || invalid(field)}
                      onCommit={(text) => send("update_analysis", { [field]: { [element]: text } })}
                    />
                  )}
                </td>
                <td class="pcw-center">
                  <input
                    type="radio"
                    name={group}
                    aria-label={`Use ${symbol} as balance${of}`}
                    checked={isBalance}
                    onChange={() => send("update_analysis", { [balanceField]: element })}
                  />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
