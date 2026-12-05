/** Composition as a vertical list: grows downwards (and scrolls) for alloys with many elements. */
import { useMemo } from "preact/hooks";

import { TextField } from "./components";
import { displaySymbol, elementData } from "./elements";
import type { Send, State } from "./types";

export function CompositionTable(props: {
  state: State;
  send: Send;
  suffix: string;
  invalid: (field: string) => boolean;
}) {
  const { state, send, suffix, invalid } = props;
  const { balance, composition } = state.analysis;
  // Each widget instance needs its own radio button group.
  const group = useMemo(() => `pcw-balance-${Math.random().toString(36).slice(2)}`, []);
  const balanceText =
    state.balance_value === null ? "-" : String(Number(state.balance_value.toPrecision(8)));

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
                      aria-label={`${symbol} (balance)`}
                      class={invalid("composition") ? "pcw-bad" : ""}
                    >
                      {balanceText}
                    </output>
                  ) : (
                    <TextField
                      label={`Amount of ${symbol}`}
                      hideLabel
                      numeric
                      value={composition[element] ?? ""}
                      invalid={invalid(`composition.${element}`) || invalid("composition")}
                      onCommit={(text) =>
                        send("update_analysis", { composition: { [element]: text } })
                      }
                    />
                  )}
                </td>
                <td class="pcw-center">
                  <input
                    type="radio"
                    name={group}
                    aria-label={`Use ${symbol} as balance`}
                    checked={isBalance}
                    onChange={() => send("update_analysis", { balance: element })}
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
