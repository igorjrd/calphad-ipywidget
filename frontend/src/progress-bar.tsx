import { useEffect, useState } from "preact/hooks";

import type { Progress } from "./types";

const STAGES: Record<Progress["stage"], [string, string]> = {
  starting_points: ["Finding starting points", ""],
  diagram: ["Mapping phase boundaries", "points"],
  mapping: ["Mapping the axis", "points"],
  properties: ["Computing properties", "points"],
  checking: ["Checking stability", "points"],
  liquidus: ["Searching for the liquidus", ""],
  scheil: ["Scheil: fraction solidified", "steps"],
  equilibrium: ["Equilibrium solidification", "steps"],
};

/** Seconds since the component appeared. */
function useElapsed() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => clearInterval(timer);
  }, []);
  return seconds;
}

export function ProgressBar({ progress }: { progress: Progress | null }) {
  const elapsed = useElapsed();
  const [label, unit] = progress ? STAGES[progress.stage] : ["Preparing the calculation", ""];
  const percent =
    !progress || progress.fraction < 0 ? null : Math.round(progress.fraction * 100);
  const count = progress && unit ? `${progress.points} ${unit}` : "";
  return (
    <span class="pcw-row">
      {/* without value, the bar is indeterminate */}
      <progress max={100} {...(percent === null ? {} : { value: percent })} />
      <span class="pcw-hint">
        {label}
        {percent === null ? "..." : `: ${percent}%`}
        {count && ` (${count})`} · {elapsed} s
      </span>
    </span>
  );
}
