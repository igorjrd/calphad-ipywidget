/** Small pieces reused by the views. */
import type { ComponentChildren } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import { displaySymbol } from "./elements";
import type { Issue } from "./types";

export function Tabs<T extends string>(props: {
  items: [T, string][];
  active: T;
  onChange: (id: T) => void;
  className?: string;
}) {
  return (
    <div class={`pcw-tabs ${props.className ?? ""}`} role="tablist">
      {props.items.map(([id, label]) => (
        <button
          key={id}
          type="button"
          role="tab"
          aria-selected={id === props.active}
          class={id === props.active ? "pcw-tab pcw-active" : "pcw-tab"}
          onClick={() => props.onChange(id)}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

/** Text field that only sends the value on blur or when Enter is pressed. */
export function TextField(props: {
  label: string;
  value: string;
  onCommit: (value: string) => void;
  suffix?: string;
  invalid?: boolean;
  numeric?: boolean;
  hideLabel?: boolean;
  /** ``id`` of a ``datalist`` with suggestions. */
  list?: string;
}) {
  const [text, setText] = useState(props.value);
  useEffect(() => setText(props.value), [props.value]);
  const commit = () => {
    if (text !== props.value) props.onCommit(text);
  };
  return (
    <label class="pcw-field">
      {!props.hideLabel && <span>{props.label}</span>}
      <span class="pcw-input">
        <input
          aria-label={props.hideLabel ? props.label : undefined}
          type="text"
          list={props.list}
          inputMode={props.numeric ? "decimal" : "text"}
          value={text}
          aria-invalid={props.invalid}
          onInput={(event) => setText(event.currentTarget.value)}
          onBlur={commit}
          onKeyDown={(event) => event.key === "Enter" && commit()}
        />
        {props.suffix && <em>{props.suffix}</em>}
      </span>
    </label>
  );
}

/** Keeps the menu faithful to the state, even when the kernel rejects the choice made. */
export function useSyncedSelect(value: string) {
  const ref = useRef<HTMLSelectElement>(null);
  useLayoutEffect(() => {
    if (ref.current && ref.current.value !== value) ref.current.value = value;
  });
  return ref;
}

export function Select(props: {
  label: string;
  value: string;
  options: [string, string][];
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  const select = useSyncedSelect(props.value);
  return (
    <label class="pcw-field">
      <span>{props.label}</span>
      <select
        ref={select}
        disabled={props.disabled}
        onChange={(event) => props.onChange(event.currentTarget.value)}
      >
        {props.options.map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </select>
    </label>
  );
}

export function Group(props: { title: string; children: ComponentChildren }) {
  return (
    <fieldset class="pcw-group">
      <legend>{props.title}</legend>
      {props.children}
    </fieldset>
  );
}

export function IssueList({ issues: all }: { issues: Issue[] }) {
  const missing = all.filter((issue) => issue.field.startsWith("composition."));
  const names = missing.map((issue) => displaySymbol(issue.field.split(".")[1]));
  const issues =
    missing.length > 2
      ? [
          { field: "composition.*", message: `Enter the amount of: ${names.join(", ")}.` },
          ...all.filter((issue) => !missing.includes(issue)),
        ]
      : all;
  if (!issues.length) return null;
  return (
    <ul class="pcw-issues">
      {issues.map((issue) => (
        <li key={issue.field}>{issue.message}</li>
      ))}
    </ul>
  );
}

export const Empty = ({ children }: { children: ComponentChildren }) => (
  <p class="pcw-empty">{children}</p>
);
