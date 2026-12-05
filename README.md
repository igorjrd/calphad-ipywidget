# pycalphad-widgets

Widget for Google Colab and Jupyter that makes
[pycalphad](https://pycalphad.org) easier to use, following the flow
**System → Analysis → Results**.

Current state: system definition (database, elements, phases) and four analyses:

* **One Axis:** equilibrium of an alloy as a function of temperature (pycalphad's
  `StepStrategy`);
* **Scheil:** phases formed along solidification without diffusion in the solid
  ([`scheil`](https://scheil.readthedocs.io) package), with equilibrium solidification as a
  reference;
* **Binary phase diagram:** temperature x composition (pycalphad's `TielineStrategy`);
* **Ternary phase diagram:** isothermal section (same strategy).

Calculations started from the widget can be cancelled.

## Usage

```python
from pycalphad_widgets import CalphadWidget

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

Things to know:

* **Time:** on the development machine, a binary alloy takes about 1 s; alloys with 4 to 5
  elements, 45 to 50 s.
* **Metastability warning:** `StepStrategy` may follow a metastable equilibrium without
  noticing. The widget recomputes a sample of the points independently and warns when it
  finds a lower energy. The check is by sampling (it can miss narrow ranges) and does not
  fix the result. It takes about a third of the time and can be turned off:

```python
from pycalphad_widgets.backends.pycalphad_backend import PycalphadBackend

CalphadWidget("my.tdb", backend=PycalphadBackend(check_stability=False))
```

## Scheil

Choose **Scheil** under "Analysis type", or from Python:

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

```python
w = CalphadWidget("my.tdb", elements=["Pb", "Sn"])
w.set_binary(x_element="Sn", temperature_unit="C", start=0, stop=350, step=10)
w.set_binary(composition_step=2)  # mol %
result = w.run()

w = CalphadWidget("my.tdb", elements=["Al", "Cu", "Mg"])
w.set_ternary(temperature=400, x_element="Cu", y_element="Mg")  # Al: bottom-left corner
result = w.run()

w.plot()  # also w.plot(amount="mass", tielines=False, invariants=False)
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
* **Not supported:** liquidus projections, isopleths, and systems with a different number of
  elements than the diagram.

## Cancelling a calculation

The **Cancel calculation** button appears while any analysis runs. For that, the widget
computes in a thread of the kernel:

* a cancelled calculation is discarded; the previous result is kept;
* it usually stops in less than 2 s (see the caveats in
  [docs/architecture.md](docs/architecture.md#cancellation));
* other cells can run meanwhile; changes to the system or analysis made during the
  calculation do not affect it.

`w.run()` from Python stays synchronous: stop it with the notebook's interrupt. To also make
the button synchronous (no thread, no cancel button), use `CalphadWidget(...,
background=False)`. `w.wait()` blocks until a calculation started with the button ends, but
call it from scripts or tests: in a notebook it holds the kernel and the cancel message.

## Google Colab

The background calculation has been tested in JupyterLab, **not yet in Colab**. If the
progress or the result does not show up there, use `background=False`.

Build the package, upload the `.whl` file to the session and install it:

```
uv build
```

```
%pip install pycalphad_widgets-0.1.0-py3-none-any.whl
```

## Development

```
uv sync
uv run pytest
uv run ruff check .
uv run jupyter lab examples/demo.ipynb
```

Frontend (only needed when changing `frontend/src`):

```
cd frontend
npm install
npm run build
```

`examples/demo.tdb` is **fictitious** and only serves to exercise the interface.

Architecture and integration plan: [docs/architecture.md](docs/architecture.md).
