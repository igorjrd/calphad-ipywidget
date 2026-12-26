/** Part of a composition axis to show. It only changes the plot. */
import { useState } from "preact/hooks";

import { TextField } from "./components";

export function useCompositionRange() {
  const [limits, setLimits] = useState<[string, string]>(["0", "1"]);
  const [from, to] = limits.map((text) => (text.trim() ? Number(text.replace(",", ".")) : NaN));
  const valid = from >= 0 && to <= 1 && from < to;
  const range: [number, number] = valid ? [from, to] : [0, 1];
  return { limits, setLimits, valid, range };
}

export function CompositionRange(props: ReturnType<typeof useCompositionRange> & { suffix: string }) {
  const { limits, setLimits, valid } = props;
  return (
    <>
      <div class="pcw-grid">
        {(["from", "to"] as const).map((end, n) => (
          <TextField
            key={end}
            label={`Composition ${end}`}
            suffix={props.suffix}
            numeric
            value={limits[n]}
            invalid={!valid}
            onCommit={(text) => setLimits(n ? [limits[0], text] : [text, limits[1]])}
          />
        ))}
      </div>
      {!valid && <p class="pcw-hint">Use two fractions between 0 and 1, the first one smaller.</p>}
    </>
  );
}
