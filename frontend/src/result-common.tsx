/** Pieces shared by the result views. */
import { formatAmount, type Series } from "./chart";
import { Tabs } from "./components";
import { displaySymbol } from "./elements";
import type { CalculationRequest, Send } from "./types";

export type Amount = "mole" | "mass";
export type Unit = "C" | "K";

export const offset = (unit: Unit) => (unit === "C" ? 273.15 : 0);
export const degrees = (unit: Unit) => (unit === "C" ? "°C" : "K");
export const basisName = (amount: Amount) => (amount === "mole" ? "Mole" : "Mass");

export function download(name: string, header: string[], rows: (number | string | null)[][]) {
  // Expressions such as X(FCC_A1,CR) contain commas.
  const cell = (value: number | string | null) =>
    typeof value === "string" && /[",\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value;
  const text = [header, ...rows].map((row) => row.map(cell).join(",")).join("\n") + "\n";
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function alloyTitle({ system, analysis }: CalculationRequest) {
  const mass = analysis.composition_basis === "mass";
  const amounts = Object.entries(analysis.composition ?? {}).map(
    ([element, value]) => `${Number((value * 100).toPrecision(6))} ${displaySymbol(element)}`,
  );
  const alloy = amounts.length
    ? `${displaySymbol(analysis.balance!)} + ${amounts.join(", ")} (${mass ? "mass" : "mol"} %)`
    : displaySymbol(analysis.balance!);
  return `${alloy} · ${system.database}`;
}

export function Warnings({ warnings }: { warnings: string[] }) {
  if (!warnings.length) return null;
  return (
    <ul class="pcw-warnings" role="alert">
      {warnings.map((warning) => (
        <li key={warning}>{warning}</li>
      ))}
    </ul>
  );
}

/** Mole or mass basis (stored in the analysis) and temperature unit. */
export function BasisSwitches(props: {
  send: Send;
  amount: Amount;
  unit: Unit;
  onUnit: (unit: Unit) => void;
}) {
  return (
    <>
      <Tabs<Amount>
        className="pcw-switch"
        items={[
          ["mole", "Mole fraction"],
          ["mass", "Mass fraction"],
        ]}
        active={props.amount}
        onChange={(value) => props.send("update_analysis", { phase_amount: value })}
      />
      <Tabs<Unit>
        className="pcw-switch"
        items={[
          ["C", "°C"],
          ["K", "K"],
        ]}
        active={props.unit}
        onChange={props.onUnit}
      />
    </>
  );
}

export function Legend(props: {
  series: Series[];
  hidden: Set<string>;
  onChange: (hidden: Set<string>) => void;
}) {
  const toggle = (name: string) => {
    const next = new Set(props.hidden);
    if (!next.delete(name)) next.add(name);
    props.onChange(next);
  };
  return (
    <div class="pcw-legend" aria-label="Series (click to hide)">
      {props.series.map((s) => (
        <button
          key={s.name}
          type="button"
          aria-pressed={!props.hidden.has(s.name)}
          onClick={() => toggle(s.name)}
        >
          <i style={`border-color:${s.color};border-top-style:${s.dash ? "dashed" : "solid"}`} />
          {s.name}
        </button>
      ))}
    </div>
  );
}

export interface Column {
  label: string;
  values: (number | null)[];
  format?: (value: number) => string;
}

/** Collapsible table and export of what is in the plot. */
export function DataSection(props: {
  filename: string;
  columns: Column[];
  rows: number[];
  python: string;
}) {
  const { columns, rows } = props;
  const csv = () =>
    download(
      props.filename,
      columns.map((c) => c.label),
      rows.map((i) => columns.map((c) => c.values[i])),
    );
  return (
    <>
      <details>
        <summary>Data table</summary>
        <div class="pcw-scrolltable">
          <table class="pcw-table">
            <thead>
              <tr>
                {columns.map((c) => (
                  <th key={c.label}>{c.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((i) => (
                <tr key={i}>
                  {columns.map((c) => (
                    <td key={c.label}>
                      {c.values[i] === null ? "-" : (c.format ?? formatAmount)(c.values[i]!)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <div class="pcw-row">
        <button type="button" class="pcw-button" onClick={csv}>
          Download CSV
        </button>
        <span class="pcw-hint">
          In Python: <code>{props.python}</code>
        </span>
      </div>
    </>
  );
}
