# Architecture and integration with pycalphad

## Layers

```
frontend/ (Preact + TypeScript)  ->  static/widget.js, widget.css
        |  commands {command, payload}          ^  traits `state`, `result_data`, `progress`
widget.py        anywidget shell and Python API
controller.py    session state and commands (no Jupyter, no pycalphad)
jobs.py          cancellable calculation in a thread (pure Python)
core/            system, analysis, database sources (pure Python)
backends/base.py             `CalphadBackend` contract
backends/pycalphad_*.py      the ONLY modules that import pycalphad and scheil
```

Rule to keep: no pycalphad object crosses the contract. The database is an opaque *handle*;
everything else is made of `core` types. If pycalphad changes, the backend changes; if a new
version requires another approach, create another backend and inject it with
`CalphadWidget(..., backend=OtherBackend())`.

`backend.supported_analyses` enables the "Calculate" button. `PycalphadBackend` handles
`one_axis`, `scheil`, `binary`, `ternary` and `isopleth`. The results (`StepResult` in `core/results.py`,
`ScheilResult` in `core/solidification.py`, `DiagramResult` in `core/diagram.py`, `IsoplethResult` in `core/isopleth.py`) do not
depend on pycalphad: views, matplotlib plots and export use only them.

## Frontend

The interface uses anywidget + Preact + TypeScript. anywidget takes care of loading in Colab
and Jupyter without a separate extension, and the bundle is shipped in the wheel, with no CDN
dependency. Node is only needed to change the frontend; the compiled bundle is versioned in
`static/`.

Validation lives in Python. The frontend only sends what was typed and draws the `state`.

## Use of the pycalphad API (0.13.0)

| API | Status | Use here |
|---|---|---|
| `Database` | public, stable | loading and description |
| `core.utils.filter_phases`, `unpack_species` | internal | phases and species; risk of change |
| `variables` (`get_mole_fractions`) | public | conditions and mass composition conversion |
| `mapping.StepStrategy` | new | One Axis calculation |
| `mapping.TielineStrategy` | new | binary diagrams and isothermal sections |
| `mapping.IsoplethStrategy`, `variables.Component` | new in 0.13 | material to material |
| `Workspace`, `as_property` | new, reactive API | stability check |
| `equilibrium()` | today a layer over `Workspace` | not used |

Points of attention:

* pycalphad automatically imports every `pycalphad_*` package. That is why this project's
  `__init__.py` uses imports on demand.
* The TDB reader does not normalize line breaks of text read as binary, and `Database(path)`
  uses the system encoding. Loading here decodes (UTF-8 or cp1252) and normalizes before
  handing over the text.
* `DATABASE_INFO` and comments are ignored by the reader; the "Description" tab extracts them
  from the source text.
* In order/disorder pairs, `filter_phases` removes the disordered phase when the ordered one
  is checked. The interface shows this on the phase row.

## One Axis execution

`PycalphadBackend.run`:

1. Builds the conditions (K, Pa, `v.X`). A mass composition is converted once with
   `v.get_mole_fractions`, which is only valid because it is constant along the axis.
2. Runs `generate_automatic_starting_points()` and `iterate()` step by step (the same as
   `do_map()`), reporting progress.
3. Extracts the composition sets from each point of the lines (`strategy.zpf_lines`): phase
   mole fraction, composition (reordered to match `system.elements`) and molar mass. It does
   not use `get_data`.
4. Checks stability if requested (below) and hands the segments to `build_step_result`, which sorts by
   temperature, names miscibility gaps (`PHASE`, `PHASE#2`) by closest composition,
   computes the mass fractions, assembles the composition of each phase (`None` where it
   does not exist) and lists the transitions.

### Metastable equilibria

Every point of the mapping was compared with an independent `Workspace` equilibrium, using
databases from the pycalphad tests at 101325 Pa: Pb-Sn (`pbsn`, 40 Sn, 300-700 K),
Al-Co-Cr-Ni (`alcocrni`, 15 Al, 10 Co, 20 Cr, mol %, several ranges and steps between
500 and 2500 K) and Fe-Cr-Co-Nb-Ti (`mc_fecocrnbti`, equiatomic, 600-2200 K).

With pycalphad 0.13.0 the two agreed to better than 1e-9 (relative) at every point.

With 0.12.1 they differed, both ways: at some temperatures the point calculation missed a
phase that `StepStrategy` found (up to 7 J/mol), and near 1250 K in Al-Co-Cr-Ni
`StepStrategy` could end up metastable (up to 46 J/mol, depending on range and step).

For that reason the check is optional and off by default (`check_stability` in
`OneAxisAnalysis`, a checkbox in the Analysis step): it took 74 to 81% of the run time in the
three systems above. When on, the backend recomputes in `Workspace` the central point of each
segment and about 20 equally spaced points, and warns when the independent Gibbs energy is more
than 1 J/mol lower. It is a sampling detector, not a correction. Since 0.13.0 both methods share
the same candidate search, so their agreement does not prove a global minimum.
`PycalphadBackend(check_stability=False)` disables it whatever the analysis asks.

### Other axis variables (not implemented)

Assessed by reading the `StepStrategy` code, without tests:

| Axis | Expectation |
|---|---|
| `v.T`, `v.X` | supported |
| `v.P` | probably works |
| `v.W` | uncertain: the solver accepts it, but the mapping has no specific handling |
| `v.MU` | risky |

With composition on the axis, converting mass to mole before the calculation is no longer
valid: the step would have to be taken in `v.W` or the conversion done point by point.

## Scheil execution

`backends/pycalphad_scheil.py`:

1. **Liquidus:** comes down from 4500 K in 100 K steps until the alloy is fully liquid and
   then finds the first point that no longer is; bisection down to 0.1 K. Starting from the
   top keeps high-temperature gas from confusing the search.
2. **Scheil:** `scheil.simulate_scheil_solidification`, from the liquidus. The package does
   not report progress; the bar reads the `verbose` output (if the format changes, only the
   bar stops).
3. **Equilibrium:** points in `Workspace` at each step, with bisection at the solidus. It
   does not use `scheil.simulate_equilibrium_solidification`, which drops the second
   composition set of a phase in miscibility gaps. Disordered configurations get the
   disordered name, as in Scheil (`scheil.ordering`).
4. `core/solidification.py` accumulates the solid increments, computes the mass basis (the
   liquid closes the balance) and the compositions, and splits the path into `regions`:
   consecutive steps with the same set of solids forming. The widget and matplotlib draw the
   same regions (the colors are duplicated in `solidification-chart.tsx`).

The same `Workspace` is reused between points; creating one per point made the search and the
equilibrium several times slower.

Cross-check: in Al-4Cu-1.5Mg (mass %, `COST507`), the liquidus (642.3 °C) and solidus
(546.0 °C) of the equilibrium path agree with One Axis (642.3 and 546.1 °C).

## Properties and variables

`core/variables.py` is the single vocabulary for what a One Axis result holds (`NP(FCC_A1)`,
`H`, `MU(CR)`...). It parses expressions with `ast`, accepting only arithmetic, a fixed list
of functions and variable placeholders, and evaluates them point by point. `StepResult` maps
each variable to a series (`StepResult._column`). The interface does not evaluate anything:
it sends the axes (`set_plot`) and draws the `plot_data` trait, so Python and the widget
cannot disagree.

The backend only fills dictionaries: `Equilibrium.properties` (system) and
`PhaseState.properties` (phases). A new property is a new key there, plus an entry in
`core/variables.py`. A backend that fills none still works; the variables are then reported as
unavailable.

In `pycalphad_backend.py` the values come from the points of the mapping
(`get_property`, `get_local_property`), without solving the equilibria again: `GM`, `HM`,
`SM`, `MU(el)`, `HM.T` for the system and `GM`, `HM`, `SM`, `CPM` for each phase. Activities
need the pure-element energies, obtained with `calculate` for all temperatures at once.
`H`, `CP` and `MU` agreed with independent `Workspace` equilibria in Pb-Sn.

Found while testing: at a point where a phase has zero amount, `HM.T` returns a value that
belongs to neither side of the jump (about 26 against 115 J/(mol·K) at the Pb-Sn liquidus),
so it is stored as undefined. With a single element, pycalphad cannot index the chemical
potential; `G` is used.

## Diagram execution

`backends/pycalphad_diagram.py`, with `TielineStrategy` for both kinds (the `BinaryStrategy`
and `TernaryStrategy` names are deprecated):

1. Conditions: `v.X(x_element)` from 0 to 1, plus `v.T` over the range (binary) or `v.T`
   fixed and `v.X(y_element)` from 0 to 1 (ternary).
2. `generate_automatic_starting_points()` (one long call) and `iterate()` step by step.
3. Lines points with two composition sets become boundaries; nodes with three become
   invariants.
4. `core/diagram.py` computes mass fractions, removes repeated invariants and looks for
   **loose ends** (`loose_ends`): a boundary should end at a temperature limit, a composition
   edge, a critical or congruent point, an invariant or another boundary. Otherwise the result
   carries a warning. It was motivated by Al-Fe (`Al-Fe_sundman2009.tdb`), where the redundant
   `B2_BCC` phase made the Fe-rich solidus and liquidus disappear.

The plot is drawn twice, in `core/diagram.py` (matplotlib) and `diagram-chart.tsx` (SVG); the
phase colors are duplicated (`PHASE_COLORS` and `chart.tsx`).

## Material-to-material execution

`backends/pycalphad_isopleth.py`, with `IsoplethStrategy`:

1. Each material is a `v.Component` of 100 g (mass basis) or 1 mol of atoms (mole basis), so
   `v.X` of component B is the mass or mole fraction of material B.
2. The basis is completed with as many elements as needed, held at zero (`v.X(el) = 0`).
3. The axis ends at `1 - 1e-9`. At the limit pycalphad would use (`1 - 1e-16`), the solver
   fails with "Constraint matrix is not square" when two or more components of the basis are
   absent (seen with 0.13.0 and `COST507`, Al-Cu to Al-Mg-Si).
4. `get_invariant_data` raises for the whole map when a node has no segment inside the section
   (pycalphad 0.13.0, some materials lacking elements), so it is called one node at a time.
5. `get_zpf_data` and `get_invariant_data` give the lines; `core/isopleth.py` adds the other
   basis of the axis and joins the repeated invariants.

The tests check points of the lines against equilibria written in element mass fractions,
without components. There is no detector of missing lines, unlike `loose_ends` in diagrams.

## Cancellation

The `run` command of the interface starts a `Job` (`jobs.py`) and returns at once, so the
kernel can receive the `cancel` message. Cancellation has two stages:

1. **Cooperative:** the progress callback, called by the backends between steps, raises
   `CalculationCancelled`.
2. **Forced:** if the thread is still alive after 1 s, the same exception is raised inside it
   with CPython's `PyThreadState_SetAsyncExc`. This is needed because
   `generate_automatic_starting_points()` can run for about 50 s without returning.

`CalculationCancelled` derives from `BaseException`, so `except Exception` blocks do not
swallow it. A backend must let it through.

Caveats of the forced stage:

* it is CPython specific and only acts between Python instructions: one long call into native
  code finishes first;
* it can interrupt library code anywhere. The result is discarded and calculating again
  worked in the tests, but a cache inside a library could in theory be left half written. If
  odd errors follow a cancellation, restart the kernel;
* a stricter alternative is to compute in a separate process, which can be killed safely.
  It was not chosen because it needs to send the database and results between processes and
  to pay pycalphad's startup in each of them.

Times measured on the development machine: 1.1 s while finding starting points (forced),
under 0.1 s while mapping, 0.3 s in Scheil.

Scheil reports progress by replacing `print` only inside `scheil.simulate`, with the reader
local to the thread, so output of other cells is not captured during a background run.

## How to add an analysis

1. In `core/analysis.py`, create the specification with a new `kind`, add the fields to
   `AnalysisDraft` (the composition is shared between analyses) and validate them in `build`.
2. Handle the `kind` in the backend `run` and include it in `supported_analyses`.
3. Create the result type in `core` and the views in the frontend.
