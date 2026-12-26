/** Mirror of the dictionary produced by `Controller.view()` in Python. */

export interface Issue {
  field: string;
  message: string;
}

export interface DatabaseEntry {
  id: string;
  name: string;
  description: string;
}

export interface DatabaseInfo {
  elements: string[];
  molar_masses: Record<string, number>;
  has_vacancy: boolean;
  has_electron: boolean;
  phase_count: number;
  species_count: number;
  description: string;
  references: [string, string][];
  origin: string;
}

export interface Phase {
  name: string;
  site_ratios: number[];
  constituents: string[][];
  disordered_partner: string | null;
  ordered_partner: string | null;
  problem: string | null;
  included: boolean;
  covered: boolean;
}

export interface Species {
  name: string;
  constituents: Record<string, number>;
  charge: number;
}

export type Kind = "one_axis" | "scheil" | "binary" | "ternary" | "isopleth";
export type Side = "a" | "b";

export interface AnalysisDraft {
  kind: Kind;
  composition_unit: string;
  composition: Record<string, string>;
  balance: string;
  temperature_unit: string;
  start: string;
  stop: string;
  step: string;
  pressure: string;
  phase_amount: string;
  check_stability: boolean;
  liquid_phase: string;
  scheil_step: string;
  stop_liquid: string;
  compare_equilibrium: boolean;
  x_element: string;
  y_element: string;
  composition_step: string;
  isotherm: string;
  /** Material to material: independent elements of each one. */
  material_a: Record<string, string>;
  material_b: Record<string, string>;
  balance_a: string;
  balance_b: string;
}

export interface CalculationRequest {
  system: { database: string; elements: string[]; components: string[]; phases: string[] };
  analysis: {
    kind: Kind;
    /** One Axis and Scheil only. */
    composition_basis?: "mole" | "mass";
    composition?: Record<string, number>;
    balance?: string;
    /** Material to material only: fractions of the elements of each one. */
    material_a?: Record<string, number>;
    material_b?: Record<string, number>;
    balance_a?: string;
    balance_b?: string;
    pressure: number;
    phase_amount: "mole" | "mass";
    /** Diagrams only: elements on the axes and the dependent one. */
    x_element?: string;
    y_element?: string;
    other?: string;
    composition_step?: number;
    /** Ternary only, in K. */
    temperature?: number;
    /** One Axis, binary and material to material. */
    axis?: { variable: string; start: number; stop: number; step: number };
    /** Scheil only. */
    liquid_phase?: string;
    step?: number;
    stop_liquid?: number;
  };
}

export interface State {
  databases: DatabaseEntry[];
  current: string | null;
  database: DatabaseInfo | null;
  elements: string[];
  phases: Phase[];
  selected_phases: string[];
  species: Species[];
  analysis: AnalysisDraft;
  balance_value: number | null;
  /** Amount of the balance element of each material. */
  material_balance: Record<Side, number | null>;
  /** Liquid phase that Scheil will use (empty if there is none). */
  liquid_phase: string;
  system_issues: Issue[];
  analysis_issues: Issue[];
  request: CalculationRequest | null;
  can_run: boolean;
  /** There is a result, but the system or the analysis changed after it. */
  result_stale: boolean;
  backend_version: string;
  error: string | null;
  notice: string | null;
  /** A calculation is running in a thread of the kernel. */
  running: boolean;
  cancelling: boolean;
  /** Axes of the free plot of a One Axis result. */
  plot: { x: string; y: string[] };
  /** Elements that a diagram will use on the x and y axes. */
  axis_elements: [string, string];
}

export interface PhaseSeries {
  name: string;
  mole: number[];
  mass: number[];
  /** Phase composition: [element][point]; ``null`` where the phase does not exist. */
  x: (number | null)[][];
  w: (number | null)[][];
}

export interface StepResult {
  request: CalculationRequest;
  temperatures: number[];
  phases: PhaseSeries[];
  transitions: { temperature: number; appears: string[]; disappears: string[] }[];
  warnings: string[];
  elapsed: number;
}

/** Stretch of the solidification in which the same set of phases takes part. */
export interface Region {
  phases: string[];
  start: number;
  end: number;
}

export interface SolidificationPath {
  /** K, in cooling order. */
  temperatures: number[];
  liquid: string;
  phases: PhaseSeries[];
  regions: Region[];
}

export interface ScheilResult {
  request: CalculationRequest;
  liquidus: number;
  scheil: SolidificationPath;
  equilibrium: SolidificationPath | null;
  warnings: string[];
  elapsed: number;
}

export interface Boundary {
  temperatures: number[];
  /** The two phases in equilibrium; ``x``/``w``: [element][point]. */
  sides: { phase: string; x: number[][]; w: number[][] }[];
}

export interface DiagramResult {
  request: CalculationRequest;
  boundaries: Boundary[];
  /** Three-phase equilibria; ``x``/``w``: [phase][element]. */
  invariants: { temperature: number; phases: string[]; x: number[][]; w: number[][] }[];
  warnings: string[];
  elapsed: number;
}

/** Line where ``zero_phase`` has zero amount; ``x``/``w``: fraction of material B. */
export interface ZeroLine {
  zero_phase: string;
  phases: string[];
  temperatures: number[];
  x: number[];
  w: number[];
}

export interface IsoplethResult {
  request: CalculationRequest;
  lines: ZeroLine[];
  invariants: { temperature: number; phases: string[]; x: number[]; w: number[] }[];
  warnings: string[];
  elapsed: number;
}

export interface Curve {
  name: string;
  label: string;
  unit: string;
  values: (number | null)[];
}

export interface PlotData {
  x: Curve | null;
  series: Curve[];
  errors: string[];
  variables: string[];
}

export type Result = StepResult | ScheilResult | DiagramResult | IsoplethResult;

export const isScheil = (result: Result): result is ScheilResult => "scheil" in result;
export const isDiagram = (result: Result): result is DiagramResult => "boundaries" in result;
export const isIsopleth = (result: Result): result is IsoplethResult => "lines" in result;

export interface Progress {
  stage:
    | "starting_points"
    | "diagram"
    | "mapping"
    | "checking"
    | "liquidus"
    | "scheil"
    | "equilibrium"
    | "properties";
  fraction: number;
  points: number;
}

export type Send = (command: string, payload?: Record<string, unknown>) => void;
