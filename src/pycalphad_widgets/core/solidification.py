"""Result of a solidification (Scheil-Gulliver), independent of the library.

The backend delivers, for each path, a sequence of steps in cooling order. Each step is
an ``Equilibrium`` whose states are:

* **Scheil:** the remaining liquid (fraction of the alloy) and the *increment* of each
  solid formed in that step (solid already formed no longer reacts);
* **equilibrium:** the phases in equilibrium, with their *total* amounts.

Cumulative fractions, the mass basis and compositions are assembled here.
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from .analysis import CalculationRequest
from .results import PRESENT, Equilibrium, PhaseSeries, label_composition_sets, resolve_options

METHODS = ("scheil", "equilibrium")
VIEWS = ("solidification", "phases")
#: Color of the first region (liquid only) and cycle of the others; same as in the widget.
REGION_COLORS = (
    "#1f2733",
    "#e3222b",
    "#008a17",
    "#257de0",
    "#00b894",
    "#6a4ce2",
    "#f2a600",
    "#ee7fac",
    "#f47230",
)
_LABEL_SPACE = 0.03  # minimum distance between region numbers, as a fraction of the axes


def region_color(index: int) -> str:
    return REGION_COLORS[0 if index == 0 else 1 + (index - 1) % (len(REGION_COLORS) - 1)]


@dataclass(frozen=True)
class Region:
    """Stretch of the solidification in which the same set of phases takes part."""

    #: The liquid and the solids forming in the region, in the order they appeared.
    phases: tuple[str, ...]
    start: int  # indices (inclusive) of the path points that bound the region
    end: int


@dataclass(frozen=True)
class SolidificationPath:
    temperatures: tuple[float, ...]  # K, in cooling order
    liquid: str  # name of the liquid phase in ``phases``
    #: ``mole``/``mass`` are fractions of the alloy in each phase (cumulative solids);
    #: ``x``/``w`` are the phase composition (in Scheil, that of the solid formed in the step).
    phases: tuple[PhaseSeries, ...]
    regions: tuple[Region, ...] = ()

    @property
    def phase_names(self) -> list[str]:
        return [series.name for series in self.phases]

    def phase(self, name: str) -> PhaseSeries:
        for series in self.phases:
            if series.name == name.upper():
                return series
        raise ValueError(f"Phase {name!r} is not in the result: {', '.join(self.phase_names)}.")

    def solid(self, amount: str = "mole") -> list[float]:
        """Solid fraction of the alloy at each step."""
        liquid = getattr(self.phase(self.liquid), amount)
        return [1.0 - value for value in liquid]


@dataclass(frozen=True)
class ScheilResult:
    request: CalculationRequest
    liquidus: float  # K
    scheil: SolidificationPath
    equilibrium: SolidificationPath | None = None
    warnings: tuple[str, ...] = ()
    elapsed: float = 0.0  # s

    @property
    def phase_names(self) -> list[str]:
        return self.scheil.phase_names

    def path(self, method: str = "scheil") -> SolidificationPath:
        if method not in METHODS:
            raise ValueError(f"method must be one of {METHODS}.")
        path = getattr(self, method)
        if path is None:
            raise ValueError("The equilibrium solidification was not calculated.")
        return path

    def composition(
        self, phase: str, amount: str | None = None, method: str = "scheil"
    ) -> dict[str, tuple]:
        """Fraction of each element inside a phase, per step (``None`` where absent)."""
        amount, _ = resolve_options(self.request, amount, "K")
        series = self.path(method).phase(phase)
        columns = series.x if amount == "mole" else series.w
        return dict(zip(self.request.system.elements, columns, strict=True))

    def table(
        self,
        amount: str | None = None,
        temperature_unit: str = "C",
        phase: str | None = None,
        method: str = "scheil",
    ) -> list[list]:
        """Header followed by one row per step: temperature, solid fraction and the
        fraction of each phase (or, with ``phase``, its composition)."""
        amount, offset = resolve_options(self.request, amount, temperature_unit)
        path = self.path(method)
        if phase is None:
            names = path.phase_names
            columns = [getattr(series, amount) for series in path.phases]
        else:
            composition = self.composition(phase, amount, method)
            prefix = "x" if amount == "mole" else "w"
            names = [f"{prefix}_{element}" for element in composition]
            columns = list(composition.values())
        solid = path.solid(amount)
        rows = [
            [t - offset, solid[i], *(c[i] for c in columns)]
            for i, t in enumerate(path.temperatures)
            if any(c[i] is not None for c in columns)
        ]
        return [[f"T_{temperature_unit}", f"solid_{amount}", *names], *rows]

    def region_table(
        self, amount: str | None = None, temperature_unit: str = "C", method: str = "scheil"
    ) -> list[list]:
        """The numbered regions of the plot: phases, temperatures and solid fractions."""
        amount, offset = resolve_options(self.request, amount, temperature_unit)
        path = self.path(method)
        solid = path.solid(amount)
        header = [
            "region",
            "phases",
            f"T_start_{temperature_unit}",
            f"T_end_{temperature_unit}",
            f"solid_{amount}_start",
            f"solid_{amount}_end",
        ]
        rows = [
            [
                number,
                " + ".join(region.phases),
                path.temperatures[region.start] - offset,
                path.temperatures[region.end] - offset,
                solid[region.start],
                solid[region.end],
            ]
            for number, region in enumerate(path.regions, start=1)
        ]
        return [header, *rows]

    def to_csv(self, path=None, **options) -> str:
        """Same options as ``table``."""
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="\n").writerows(self.table(**options))
        if path is not None:
            with open(path, "w", encoding="utf-8", newline="") as stream:
                stream.write(buffer.getvalue())
        return buffer.getvalue()

    def to_dataframe(self, **options):
        import pandas

        header, *rows = self.table(**options)
        return pandas.DataFrame(rows, columns=header)

    def plot(
        self,
        amount: str | None = None,
        temperature_unit: str = "C",
        ax=None,
        phase: str | None = None,
        view: str = "solidification",
        method: str = "scheil",
        equilibrium: bool = True,
        transition_lines: bool = False,
    ):
        """Matplotlib plot.

        By default, the phases formed along solidification: temperature as a function of
        solid fraction, in regions numbered by set of phases, with equilibrium dotted
        (``equilibrium=False`` hides it). ``transition_lines`` marks the temperature at
        which each region starts.
        ``view="phases"`` shows the fraction of each phase and ``phase="..."`` the
        composition of one phase, both versus temperature, for the chosen ``method``.
        """
        import matplotlib.pyplot as plt

        if view not in VIEWS:
            raise ValueError(f"view must be one of {VIEWS}.")
        amount, offset = resolve_options(self.request, amount, temperature_unit)
        basis = "Mole" if amount == "mole" else "Mass"
        degrees = "°C" if temperature_unit == "C" else "K"
        system = "-".join(el.title() for el in self.request.system.elements)
        solidification = phase is None and view == "solidification"
        if ax is None:
            _, ax = plt.subplots(figsize=(8, 6.5) if solidification else (8, 5))

        if solidification:
            self._plot_regions(ax, amount, offset, method, transition_lines)
            if equilibrium and method == "scheil" and self.equilibrium is not None:
                ax.plot(
                    self.equilibrium.solid(amount),
                    [t - offset for t in self.equilibrium.temperatures],
                    color="#555555",
                    linestyle=":",
                    linewidth=1.2,
                    label="Equilibrium",
                )
            ax.set_xlim(0, 1)
            ax.set_xlabel(f"{basis} fraction of solid")
            ax.set_ylabel(f"Temperature ({degrees})")
            ax.set_title(f"{system}: solidification")
            ax.legend(loc="upper right", frameon=False, fontsize=8)
            return ax

        path = self.path(method)
        x = [t - offset for t in path.temperatures]
        if phase is None:
            curves = {series.name: getattr(series, amount) for series in path.phases}
            ax.set_ylabel(f"{basis} fraction of alloy")
            ax.set_title(f"{system}: phases ({method})")
        else:
            composition = self.composition(phase, amount, method)
            curves = {el.title(): values for el, values in composition.items() if any(values)}
            ax.set_ylabel(f"{basis} fraction in phase")
            ax.set_title(f"{system}: composition of {phase.upper()} ({method})")
        for name, values in curves.items():
            y = [float("nan") if value is None else value for value in values]
            ax.plot(x, y, label=name, linewidth=2)
        ax.set_xlabel(f"Temperature ({degrees})")
        ax.set_ylim(0, 1.02 if phase is None else None)
        ax.legend(loc="center left", bbox_to_anchor=(1.01, 0.5), frameon=False)
        return ax

    def _plot_regions(self, ax, amount, offset, method, transition_lines):
        path = self.path(method)
        solid = path.solid(amount)
        temperatures = [t - offset for t in path.temperatures]
        span = (max(temperatures) - min(temperatures)) or 1.0
        labels: list[list] = []  # [x, y, numbers]
        for index, region in enumerate(path.regions):
            x = solid[region.start : region.end + 1]
            y = temperatures[region.start : region.end + 1]
            color = region_color(index)
            label = f"{index + 1}. {', '.join(region.phases)}"
            ax.plot(x, y, color=color, linewidth=2.2, label=label)
            ax.plot(x[0], y[0], "o", color=color, markersize=3)
            if transition_lines and index:
                ax.hlines(y[0], 0, x[0], color=color, linestyle=":", linewidth=1)
            at = _middle(x, y, span)
            near = labels and (
                abs(at[0] - labels[-1][0]) < _LABEL_SPACE
                and abs(at[1] - labels[-1][1]) / span < _LABEL_SPACE
            )
            if near:
                labels[-1][2].append(index + 1)
            else:
                labels.append([*at, [index + 1]])
        for x, y, numbers in labels:
            ax.annotate(
                "/".join(map(str, numbers)),
                (x, y),
                xytext=(4, 4),
                textcoords="offset points",
                fontsize=9,
                fontweight="bold",
                color="#333333",
            )

    def to_dict(self) -> dict:
        data = asdict(self)
        data["request"] = self.request.to_dict()
        return data


def build_path(
    steps: Sequence[Equilibrium],
    liquid: str,
    element_masses: Sequence[float],
    incremental: bool,
) -> SolidificationPath:
    """Assembles a path. ``incremental``: solids are increments (Scheil); otherwise they
    are totals (equilibrium), and repeated composition sets are named here."""
    if not steps:
        raise ValueError("No solidification step was calculated.")
    if incremental:  # names already assigned by the backend
        labels = [[state.phase for state in step.states] for step in steps]
    else:
        labels = label_composition_sets(steps)

    count = len(element_masses)
    alloy = _first_liquid(steps, liquid)
    alloy_mass = sum(x * m for x, m in zip(alloy, element_masses, strict=True))
    names = list(dict.fromkeys([liquid, *(name for row in labels for name in row)]))
    mole = {n: [0.0] * len(steps) for n in names}
    mass = {n: [0.0] * len(steps) for n in names}
    x = {n: [[None] * len(steps) for _ in range(count)] for n in names}
    w = {n: [[None] * len(steps) for _ in range(count)] for n in names}
    solid_mole = dict.fromkeys(names, 0.0)
    solid_mass = dict.fromkeys(names, 0.0)

    for i, (step, row) in enumerate(zip(steps, labels, strict=True)):
        present = {}
        for name, state in zip(row, step.states, strict=True):
            present[name] = state
            parts = [f * m for f, m in zip(state.composition, element_masses, strict=True)]
            molar_mass = sum(parts)
            for e in range(count):
                x[name][e][i] = state.composition[e]
                w[name][e][i] = parts[e] / molar_mass
        for name in names:
            if name == liquid:
                continue
            state = present.get(name)
            moles = max(state.moles, 0.0) if state else 0.0
            grams = moles * state.molar_mass / alloy_mass if state else 0.0
            if incremental:
                solid_mole[name] += moles
                solid_mass[name] += grams
            else:
                solid_mole[name], solid_mass[name] = moles, grams
            mole[name][i], mass[name][i] = solid_mole[name], solid_mass[name]
        if liquid in present:
            # Whatever is not solid is liquid: also guarantees the balance by mass.
            for amounts in (mole, mass):
                amounts[liquid][i] = min(max(1.0 - sum(amounts[n][i] for n in names[1:]), 0.0), 1.0)

    kept = [liquid, *sorted(n for n in names[1:] if max(mole[n]) > PRESENT)]
    return SolidificationPath(
        temperatures=tuple(step.temperature for step in steps),
        liquid=liquid,
        regions=_regions(
            liquid,
            [
                {
                    name
                    for name, state in zip(row, step.states, strict=True)
                    if name != liquid and name in kept and state.moles > PRESENT
                }
                for step, row in zip(steps, labels, strict=True)
            ],
        ),
        phases=tuple(
            PhaseSeries(
                n,
                tuple(mole[n]),
                tuple(mass[n]),
                tuple(map(tuple, x[n])),
                tuple(map(tuple, w[n])),
            )
            for n in kept
        ),
    )


def _regions(liquid: str, forming: Sequence[set[str]]) -> tuple[Region, ...]:
    """Groups consecutive steps with the same solids forming.

    The stretch between points ``i - 1`` and ``i`` belongs to the set of step ``i``. A step
    with no new solid, once solidification has started, does not open a region.
    """
    first_seen: dict[str, int] = {}
    for i, solids in enumerate(forming):
        for name in solids:
            first_seen.setdefault(name, i)
    groups = [[forming[0], 0, 0]]  # [solids, start, end]
    for i, solids in enumerate(forming[1:], start=1):
        current = groups[-1]
        if solids == current[0] or (not solids and current[0]):
            current[2] = i
        else:
            groups.append([solids, i - 1, i])
    return tuple(
        Region((liquid, *sorted(solids, key=lambda n: (first_seen[n], n))), start, end)
        for solids, start, end in groups
    )


def _middle(x: Sequence[float], y: Sequence[float], span: float) -> tuple[float, float]:
    """Point halfway along the length of a region, with both axes on the same scale."""
    lengths = [math.hypot(x[i + 1] - x[i], (y[i + 1] - y[i]) / span) for i in range(len(x) - 1)]
    half = sum(lengths) / 2
    for i, length in enumerate(lengths):
        if half <= length:
            t = half / length if length else 0.0
            return x[i] + t * (x[i + 1] - x[i]), y[i] + t * (y[i + 1] - y[i])
        half -= length
    return x[0], y[0]


def _first_liquid(steps: Sequence[Equilibrium], liquid: str) -> tuple[float, ...]:
    """Alloy composition: that of the liquid in the first step."""
    for state in steps[0].states:
        if state.phase == liquid:
            return state.composition
    raise ValueError("Solidification must start with the alloy fully liquid.")
