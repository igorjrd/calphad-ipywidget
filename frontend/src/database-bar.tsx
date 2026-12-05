import { useRef, useState } from "preact/hooks";

import { Group, useSyncedSelect } from "./components";
import type { Send, State } from "./types";

/** Decodes like Python does: UTF-8 and, if that fails, Windows-1252 (old TDBs). */
async function readText(file: File): Promise<string> {
  const buffer = await file.arrayBuffer();
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(buffer);
  } catch {
    return new TextDecoder("windows-1252").decode(buffer);
  }
}

export function DatabaseBar({ state, send }: { state: State; send: Send }) {
  const fileInput = useRef<HTMLInputElement>(null);
  const [adding, setAdding] = useState(false);
  const [url, setUrl] = useState("");

  const select = useSyncedSelect(state.current ?? "");

  const addFile = async (input: HTMLInputElement) => {
    const file = input.files?.[0];
    input.value = "";
    if (file) send("add_file", { filename: file.name, content: await readText(file) });
  };
  const addUrl = () => {
    if (!url.trim()) return;
    send("add_url", { url: url.trim() });
    setUrl("");
    setAdding(false);
  };

  return (
    <Group title="Database">
      <div class="pcw-row">
        <select
          ref={select}
          class="pcw-grow"
          aria-label="Database"
          disabled={!state.databases.length}
          onChange={(event) => send("select_database", { id: event.currentTarget.value })}
        >
          {!state.current && (
            <option value="" disabled>
              {state.databases.length ? "Select a database" : "No database loaded"}
            </option>
          )}
          {state.databases.map((entry) => (
            <option key={entry.id} value={entry.id}>
              {entry.description ? `${entry.name}: ${entry.description}` : entry.name}
            </option>
          ))}
        </select>
        <button type="button" class="pcw-button" onClick={() => fileInput.current?.click()}>
          Open file
        </button>
        <button
          type="button"
          class="pcw-button"
          aria-expanded={adding}
          onClick={() => setAdding(!adding)}
        >
          Open URL
        </button>
        <button
          type="button"
          class="pcw-button"
          disabled={!state.current}
          onClick={() => send("remove_database", { id: state.current })}
        >
          Remove
        </button>
        <input
          ref={fileInput}
          type="file"
          accept=".tdb,.TDB,.dat,.json"
          hidden
          onChange={(event) => addFile(event.currentTarget)}
        />
      </div>
      {adding && (
        <div class="pcw-row">
          <input
            type="url"
            class="pcw-grow"
            aria-label="URL of the database or catalog"
            placeholder="https://.../database.tdb or catalog.json"
            value={url}
            onInput={(event) => setUrl(event.currentTarget.value)}
            onKeyDown={(event) => event.key === "Enter" && addUrl()}
          />
          <button type="button" class="pcw-button pcw-primary" onClick={addUrl}>
            Load
          </button>
        </div>
      )}
    </Group>
  );
}
