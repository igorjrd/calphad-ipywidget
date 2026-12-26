# calphad-ipywidget

Widget for [Jupyter](https://jupyter.org) and [Google Colab](https://colab.google) that
makes [CALPHAD](https://en.wikipedia.org/wiki/CALPHAD) calculations easier to run, with a
graphical user interface that helps set up calculations and analyses for specific use cases.
It uses [pycalphad](https://pycalphad.org) as the calculation backend.

The interface follows the flow **System → Analysis → Results**.

Current state: system definition (database, elements, phases) and five analyses:

* **One Axis:** equilibrium of an alloy as a function of temperature (pycalphad's
  `StepStrategy`), with thermodynamic properties and plots with free axes;
* **Scheil:** phases formed along solidification without diffusion in the solid
  ([`scheil`](https://scheil.readthedocs.io) package), with equilibrium solidification as a
  reference;
* **Binary phase diagram:** temperature x composition (pycalphad's `TielineStrategy`);
* **Ternary phase diagram:** isothermal section (same strategy);
* **Material to material:** temperature x composition of mixtures of two materials, an
  isopleth (pycalphad's `IsoplethStrategy`).

Calculations started from the widget can be cancelled (except in Google Colab, see
[Google Colab](#google-colab)).

<p align="center"><img src="https://raw.githubusercontent.com/igorjrd/calphad-ipywidget/main/docs/images/system.png" alt="System step: database selection and periodic table" width="600"></p>

The figures in this document were computed with databases of the pycalphad test suite
(`COST507.tdb` and `pbsn.tdb`).

## Installation

```
pip install calphad-ipywidget
```

Python 3.11 or newer.

## Usage

**In Google Colab, always create the widget with `background=False`** (details in
[Google Colab](#google-colab)).

```python
from calphad_ipywidget import CalphadWidget

w = CalphadWidget("my.tdb", elements=["Fe", "Cr", "Ni"])
w
```

Ways of providing databases:

```python
CalphadWidget()  # load from the widget itself
CalphadWidget("my.tdb")  # file (.tdb or .dat)
CalphadWidget("https://example.org/my.tdb")  # URL
CalphadWidget("catalog.json")  # catalog in a file
CalphadWidget("https://example.org/catalog.json")  # catalog at a URL
CalphadWidget({"Steels": "steels.tdb", "Al": {"url": "https://example.org/al.tdb"}})
```

Catalog format (relative links start from the location of the catalog itself):

```json
{"databases": [{"name": "Steels", "url": "steels.tdb", "description": "Fe-C-Cr"}]}
```

From Python:

```python
w.select_elements("Fe", "Cr", "Ni")
w.exclude_phases("SIGMA")
w.set_one_axis(composition={"Cr": 18, "Ni": 8}, temperature_unit="C", start=300, stop=1600)
w.system  # SystemDefinition
w.calculation_request()  # validated system + analysis (K, Pa, fractions)
```

## Calculation and results

Use the **Calculate** button in the Analysis step (the Results step is unlocked after the
first calculation), or from Python:

```python
result = w.run()  # the same as w.result after the calculation
w.plot()  # matplotlib plot (w.plot(amount="mass", temperature_unit="K"))
result.to_dataframe()  # one column per phase
result.to_csv("phases.csv")
result.transitions  # temperatures (K) at which phases appear or disappear
result.warnings

# composition of a phase (amount="mole" or "mass")
w.plot(phase="BCC_A2")
result.composition("BCC_A2")  # {element: values per temperature; None where the phase is absent}
result.to_dataframe(phase="BCC_A2")
result.to_csv("bcc.csv", phase="BCC_A2")
```

The widget has two views, both interactive (mole or mass fraction, °C or K, log scale, a
legend that hides series), with a data table and CSV export:

* **Phase amounts**, with the table of transitions;
* **Phase compositions**: for a chosen phase, the fraction of each element inside it along
  temperature.

<p align="center"><img src="https://raw.githubusercontent.com/igorjrd/calphad-ipywidget/main/docs/images/one-axis.png" alt="One Axis result: phase amounts against temperature and transitions" width="600"></p>

Things to know:

* **Time:** on the development machine, One Axis takes about 0.1 s for a binary alloy and
  about 1 s for alloys with 4 to 5 elements (test databases, 10 K step).
* **Metastability check (off by default):** `StepStrategy` may follow a metastable equilibrium
  without noticing. Tick **Check for metastable equilibria** in the Analysis step to recompute a
  sample of the points independently and get a warning when a lower energy is found. The check
  is by sampling (it can miss narrow ranges), does not fix the result and makes the calculation
  several times slower. From Python:

```python
w.set_one_axis(check_stability=True)
```

## Properties and free axes (One Axis)

The **Custom plot** view chooses what goes on each axis. There are ready-made y axes
(enthalpy, heat capacity, entropy, Gibbs energy, per phase, chemical potentials,
activities), and both fields accept variables and expressions; separate curves with `;`.

<p align="center"><img src="https://raw.githubusercontent.com/igorjrd/calphad-ipywidget/main/docs/images/custom-plot.png" alt="Custom plot view: enthalpy per gram against temperature" width="600"></p>

| Expression | Meaning |
|---|---|
| `T`, `TC` | temperature in K and °C (an axis that is just `T` follows the unit chosen) |
| `NP(phase)`, `WP(phase)` | mole and mass fraction of a phase |
| `X(el)`, `W(el)` | mole and mass fraction of an element in the alloy |
| `X(phase,el)`, `W(phase,el)` | the same inside a phase |
| `G`, `H`, `S`, `CP` | of the system, per mole of atoms (J, K) |
| `G(phase)`, `H(phase)`, `S(phase)`, `CP(phase)` | of one phase, per mole of its atoms |
| `MU(el)`, `AC(el)` | chemical potential and activity |
| `M` | molar mass of the alloy, g/mol: `H/M` is J/g |

Operators: `+ - * / **`, parentheses, `ln`, `log10`, `exp`, `sqrt`, `abs`, `min`, `max`.
Expressions are parsed by the package, never executed as Python.

```python
result.variables()  # what this result offers
result.values("X(FCC_A1,CR)/X(CR)")  # one value per temperature; None where undefined
result.to_dataframe(columns=["H", "CP", "NP(LIQUID)"])
w.plot(y=["CP"])
w.plot(x="NP(LIQUID)", y=["X(LIQUID,CU)", "X(FCC_A1,CU)"])
w.set_plot(x="T", y="H/M")  # what the Custom plot view shows
```

* `H`, `G`, `S` and `MU` use the reference of the database (usually the stable elements at
  298.15 K).
* The system `CP` is the derivative of the equilibrium enthalpy: inside a transformation it
  includes the heat of that transformation. It has no value exactly at a temperature where a
  phase appears or vanishes, and the latent heat of an invariant reaction shows as a jump in
  `H`, not in `CP`. `CP(phase)` is that of the phase at fixed constitution.
* Activities refer to the pure element at the same temperature, in the structure the database
  declares as its reference. Elements whose reference is not a phase of the database (such as
  a gas molecule) have no activity.
* Computing the properties added about 6% to a 4-element calculation (4 s in 70 s). To skip
  it: `PycalphadBackend(properties=False)`.
* Not yet included: driving force of absent phases, T0, site fractions, and overlaying
  different calculations.

## Scheil

Choose **Scheil** under "Analysis type", or from Python:

<p align="center"><img src="https://raw.githubusercontent.com/igorjrd/calphad-ipywidget/main/docs/images/scheil.png" alt="Scheil result: numbered regions of the solidification path" width="600"></p>


```python
w.set_scheil(composition={"Cu": 4, "Mg": 1.5}, balance="Al")
w.set_scheil(step=1, stop_liquid=0.01, compare_equilibrium=True)  # K and % of liquid
result = w.run()

result.liquidus  # K
result.scheil.temperatures[-1]  # end of solidification (K)
w.plot()  # phases on solidification: temperature x solid fraction, in numbered regions
w.plot(transition_lines=True, equilibrium=False)  # mark transitions; hide equilibrium
result.region_table()  # regions: phases, temperatures and solid fractions
w.plot(view="phases")  # fraction of each phase x temperature
w.plot(phase="LIQUID")  # composition of a phase; accepts method="equilibrium"
result.to_dataframe()  # also with phase=... and method=...
```

* The liquidus is found automatically; there is no starting temperature to provide.
* The main plot splits the Scheil curve into numbered, colored regions, one for each set of
  phases forming together with the liquid; a phase that stops forming leaves the label. The
  table below is the legend (hovering highlights the region). Equilibrium is shown dotted.
  Region limits have the resolution of the temperature step: reduce the step to locate them
  better.
* There is also a table of the solid phases (when they appear and how much there is at the
  end), and the phase amounts and compositions, with temperature or solid fraction on the
  x axis. In Scheil, the composition of a solid is that of the material formed in each step.
* When the liquid runs out at an invariant reaction, the remainder is assigned at once to
  the phases of that point, and the result warns about it.
* **Limits:** pressure fixed at 101325 Pa; no back diffusion in the solid; a miscibility gap
  in the liquid is not supported. The One Axis metastability check does not apply here.
* **Time** (development machine): Al-Cu-Mg, about 33 s. Fe-Cr-Co-Nb-Ti, with a long
  solidification range: 235 s with a 1 K step, 83 s with 3 K and 53 s with 5 K, changing the
  final fraction of the main phase from 0.9901 to 0.9909 (5 K step).

## Phase diagrams

Choose a diagram under "Analysis type", or from Python. The system must have **exactly** two
(binary) or three (ternary) elements:

<p align="center"><img src="https://raw.githubusercontent.com/igorjrd/calphad-ipywidget/main/docs/images/binary-analysis.png" alt="Analysis step with the settings of a binary phase diagram" width="600"></p>
<p align="center"><img src="https://raw.githubusercontent.com/igorjrd/calphad-ipywidget/main/docs/images/binary.png" alt="Pb-Sn binary phase diagram with tie-lines and the eutectic" width="600"></p>
<p align="center"><img src="https://raw.githubusercontent.com/igorjrd/calphad-ipywidget/main/docs/images/ternary.png" alt="Al-Cu-Mg isothermal section at 400 °C" width="600"></p>

```python
w = CalphadWidget("my.tdb", elements=["Pb", "Sn"])
w.set_binary(x_element="Sn", temperature_unit="C", start=0, stop=350, step=10)
w.set_binary(composition_step=2)  # mol %
result = w.run()

w = CalphadWidget("my.tdb", elements=["Al", "Cu", "Mg"])
w.set_ternary(temperature=400, x_element="Cu", y_element="Mg")  # Al: bottom-left corner
result = w.run()

w.plot()  # also w.plot(amount="mass", tielines=False, invariants=False)
w.plot(x_range=(0, 0.3))  # part of the composition axis of a binary (no recalculation)
result.boundaries  # two-phase lines; each point is a tie-line
result.invariants  # three-phase equilibria
result.to_dataframe()  # one row per tie-line
result.invariant_table()
result.to_csv("diagram.csv")
result.warnings
```

The plot has tie-lines, three-phase equilibria, tooltips, mole or mass fraction, °C or K, a
legend that hides phases and CSV export.

* **Time** (development machine): Pb-Sn, 2 s; Al-Cu-Mg isothermal section with 47 phases,
  about 50 s; Al-Fe with all phases from 300 to 1700 °C, a bit over 2 min. Finding the
  starting points can take most of the first minute, and the progress bar cannot show a
  percentage.
* **Gaps:** the mapping may lose part of a diagram without raising an error. The widget warns
  when a boundary stops without reaching a limit or another equilibrium. In the pycalphad
  test database for Al-Fe, excluding the redundant `B2_BCC` phase recovers the missing
  Fe-rich solidus and liquidus. The warning is a heuristic: absence of it is no proof that the
  diagram is complete.
* **Not supported:** liquidus projections, and systems with a different number of
  elements than the diagram.

## Material to material

Temperature against the composition of mixtures of two materials, for any number of elements
(an isopleth). Choose **Material to material** under "Analysis type", or from Python:

```python
w = CalphadWidget("steels.tdb", elements=["Fe", "Cr", "Ni"])
w.set_isopleth(
    balance_a="Fe",
    material_a={"Cr": 18, "Ni": 8},  # Fe-18Cr-8Ni
    balance_b="Ni",
    material_b={"Cr": 20},  # Ni-20Cr
    composition_unit="mass_percent",  # or mole_percent, mass_fraction, mole_fraction
    temperature_unit="C",
    start=400,
    stop=1600,
    step=10,
    composition_step=1,  # % of material B
)
result = w.run()

w.plot()  # also w.plot(amount="mole", x_range=(0, 0.3), invariants=False)
result.lines  # each one: a phase with zero amount, the other phases, temperatures and x, w
result.invariants
result.to_dataframe()
result.to_csv("section.csv")
```

The horizontal axis is the fraction of material B, in the basis in which the materials were
given. Each element of the system must be in at least one material. A line is where its phase
has zero amount: the phase appears on one side and is absent on the other. Unlike in a binary
diagram, there are no tie-lines, and the regions are not labelled: hover a line to see the
phases next to it.

## Cancelling a calculation

The **Cancel calculation** button appears while any analysis runs, in Jupyter (not in Google
Colab, where `background=False` is required). For that, the widget computes in a thread of
the kernel:

* a cancelled calculation is discarded; the previous result is kept;
* it usually stops in less than 2 s (see the caveats in
  [docs/architecture.md](https://github.com/igorjrd/calphad-ipywidget/blob/main/docs/architecture.md#cancellation));
* other cells can run meanwhile; changes to the system or analysis made during the
  calculation do not affect it.

`w.run()` from Python stays synchronous: stop it with the notebook's interrupt. To also make
the button synchronous (no thread, no cancel button), use `CalphadWidget(...,
background=False)`. `w.wait()` blocks until a calculation started with the button ends, but
call it from scripts or tests: in a notebook it holds the kernel and the cancel message.

## Google Colab

**Pass `background=False` when creating the widget.** Colab needs it; the default
(`background=True`) is meant for Jupyter.

Install the package in the session:

```
%pip install calphad-ipywidget
```

```python
from calphad_ipywidget import CalphadWidget

w = CalphadWidget("my.tdb", elements=["Fe", "Cr", "Ni"], background=False)
w
```

With `background=False` the calculation runs in the kernel's main thread, so there is no
**Cancel calculation** button and other cells wait until it ends.

A notebook used in both environments can decide by itself:

```python
import sys

w = CalphadWidget("my.tdb", background="google.colab" not in sys.modules)
```

## Development

```
uv sync
uv run pytest
uv run ruff check .
uv run jupyter lab examples/demo.ipynb
```

The interface is built with [anywidget](https://anywidget.dev) and
[Preact](https://preactjs.com), in TypeScript. anywidget connects the Python class to a
JavaScript module and keeps their state in sync, so the same widget loads in Jupyter and
Colab without a separate extension; Preact renders the views with React's component model in
a small bundle. The compiled files are versioned in `src/calphad_ipywidget/static/`, so
using or installing the package does not require Node.

Frontend (only needed when changing `frontend/src`):

```
cd frontend
npm install
npm run build
```

### Releasing

Run the **Release** workflow (`.github/workflows/release.yaml`) from the Actions tab,
choosing the version bump and whether it is a pre-release. Stable releases run from `main`;
pre-releases (`X.Y.ZrcN`) run from any other branch. The workflow runs the CI, publishes to
PyPI, commits the new version, tags it and creates the GitHub release. The GitHub deployment
(environment `pypi`) links to the published version on PyPI. Do not edit the version by hand;
while the current one has not been released, it is the one published.

One-time setup, outside the repository:

* a GitHub App installed in the repository, with write access to its contents, whose id is
  in the `CI_APP_ID` variable and private key in the `CI_APP_PRIVATE_KEY` secret (it lets the
  workflow push to a protected `main`);
* [trusted publishing](https://docs.pypi.org/trusted-publishers/) on PyPI for the project
  `calphad-ipywidget`, workflow `release.yaml`, environment `pypi`.

`examples/demo.tdb` is **fictitious** and only serves to exercise the interface.

Architecture and integration plan: [docs/architecture.md](https://github.com/igorjrd/calphad-ipywidget/blob/main/docs/architecture.md).

## License

[MIT](https://github.com/igorjrd/calphad-ipywidget/blob/main/LICENSE). The compiled interface includes Preact, under its own
[MIT license](https://github.com/igorjrd/calphad-ipywidget/blob/main/src/calphad_ipywidget/static/THIRD_PARTY_LICENSES.txt).
