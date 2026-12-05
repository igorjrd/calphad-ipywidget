/** Entry point in the anywidget format. */
import { render } from "preact";
import { useCallback, useEffect, useRef, useState } from "preact/hooks";

import { AnalysisView } from "./analysis-view";
import { DatabaseBar } from "./database-bar";
import { ProgressBar } from "./progress-bar";
import { ResultsView } from "./results-view";
import { SystemView } from "./system-view";
import type { PlotData, Progress, Result, Send, State } from "./types";

/** Only what we use from the widget model (works in Jupyter and Colab). */
interface Model {
  get(name: string): any;
  on(event: string, callback: () => void): void;
  off(event: string, callback: () => void): void;
  send(content: unknown): void;
}

type Step = "system" | "analysis" | "results";
const STEPS: [Step, string][] = [
  ["system", "System"],
  ["analysis", "Analysis"],
  ["results", "Results"],
];

/** Dictionary-typed trait; empty becomes ``null``. */
function useTrait<T>(model: Model, name: string): T | null {
  const read = (): T | null => {
    const value = model.get(name);
    return value && Object.keys(value).length ? value : null;
  };
  const [value, setValue] = useState<T | null>(read);
  useEffect(() => {
    const update = () => setValue(read);
    model.on(`change:${name}`, update);
    update();
    return () => model.off(`change:${name}`, update);
  }, [model, name]);
  return value;
}

function useKernel(model: Model) {
  const [state, setState] = useState<State>(model.get("state"));
  const result = useTrait<Result>(model, "result_data");
  const progress = useTrait<Progress>(model, "progress");
  const plot = useTrait<PlotData>(model, "plot_data");
  const [pending, setPending] = useState(0);
  const sent = useRef(0);
  const base = useRef<number>(model.get("revision") ?? 0);

  useEffect(() => {
    const onState = () => setState(model.get("state"));
    const onRevision = () => {
      const answered = model.get("revision") - base.current;
      setPending(Math.max(0, sent.current - answered));
    };
    model.on("change:state", onState);
    model.on("change:revision", onRevision);
    onState();
    return () => {
      model.off("change:state", onState);
      model.off("change:revision", onRevision);
    };
  }, [model]);

  const send: Send = useCallback(
    (command, payload = {}) => {
      sent.current += 1;
      setPending((value) => value + 1);
      model.send({ command, payload });
    },
    [model],
  );
  return { state, result, plot, progress, send, busy: pending > 0 };
}

function App({ model }: { model: Model }) {
  const { state, result, plot, progress, send, busy } = useKernel(model);
  const [step, setStep] = useState<Step>("system");
  const [asked, setAsked] = useState(false);
  // Either waiting for the kernel to answer or computing in its thread.
  const running = asked || state.running;

  const calculate = () => {
    setAsked(true);
    send("run");
  };
  // Once the calculation ends without error, go to the result.
  useEffect(() => {
    if (!asked || busy || state.running) return;
    setAsked(false);
    if (!state.error && !state.notice && result) setStep("results");
  }, [asked, busy, state.running]);

  const done: Record<Step, boolean> = {
    system: state.system_issues.length === 0,
    analysis: state.system_issues.length === 0 && state.analysis_issues.length === 0,
    results: result !== null && !state.result_stale,
  };
  // Results only opens after a calculation exists.
  const locked = (id: Step) => id === "results" && !result;
  const index = STEPS.findIndex(([id]) => id === step);

  return (
    // The attribute keeps JupyterLab from capturing keys typed in the widget.
    <div class="pcw-root" data-lm-suppress-shortcuts="true" aria-busy={busy}>
      <nav class="pcw-steps">
        {STEPS.map(([id, label], position) => (
          <button
            key={id}
            type="button"
            class={id === step ? "pcw-step pcw-active" : "pcw-step"}
            aria-current={id === step ? "step" : undefined}
            disabled={locked(id)}
            title={locked(id) ? "Available after calculating, on the Analysis tab" : undefined}
            onClick={() => setStep(id)}
          >
            <span class={done[id] ? "pcw-number pcw-done" : "pcw-number"}>
              {done[id] ? "✓" : position + 1}
            </span>
            {label}
          </button>
        ))}
        <span class="pcw-status" role="status">
          {busy ? "Working..." : `pycalphad ${state.backend_version}`}
        </span>
      </nav>

      {state.error && (
        <div class="pcw-error" role="alert">
          {state.error}
        </div>
      )}

      {state.notice && (
        <p class="pcw-notice" role="status">
          {state.notice}
        </p>
      )}

      {step === "system" && <DatabaseBar state={state} send={send} />}
      {/* Views stay mounted to keep sub-tabs and filters while navigating. */}
      <div hidden={step !== "system"}>
        <SystemView state={state} send={send} />
      </div>
      <div hidden={step !== "analysis"}>
        <AnalysisView state={state} send={send} />
      </div>
      <div hidden={step !== "results"}>
        <ResultsView plot={plot} state={state} send={send} result={result} />
      </div>

      {running && (
        <div class="pcw-run pcw-row pcw-between" role="status">
          <ProgressBar progress={progress} />
          {state.running && (
            <button
              type="button"
              class="pcw-button"
              disabled={state.cancelling}
              onClick={() => send("cancel")}
            >
              {state.cancelling ? "Cancelling..." : "Cancel calculation"}
            </button>
          )}
        </div>
      )}

      <footer class="pcw-row pcw-between">
        <span class="pcw-hint">
          {state.elements.length
            ? `System: ${state.elements.join("-")} · ${state.selected_phases.length} phases`
            : "No element selected"}
        </span>
        <div class="pcw-row">
          {index > 0 && (
            <button type="button" class="pcw-button" onClick={() => setStep(STEPS[index - 1][0])}>
              Back
            </button>
          )}
          {step === "system" && (
            <button
              type="button"
              class="pcw-button pcw-primary"
              disabled={!done.system}
              onClick={() => setStep("analysis")}
            >
              Next
            </button>
          )}
          {step === "analysis" && result && (
            <button type="button" class="pcw-button" onClick={() => setStep("results")}>
              View results
            </button>
          )}
          {step === "analysis" && (
            <button
              type="button"
              class="pcw-button pcw-primary"
              disabled={!state.can_run || busy || running}
              onClick={calculate}
            >
              {running ? "Calculating..." : "Calculate"}
            </button>
          )}
        </div>
      </footer>
    </div>
  );
}

export default {
  render({ model, el }: { model: Model; el: HTMLElement }) {
    render(<App model={model} />, el);
    return () => render(null, el);
  },
};
