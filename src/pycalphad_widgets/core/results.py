"""Result of a calculation, independent of the library that produced it.

The backend only has to deliver the equilibria grouped into *segments* (sequences in
which the set of phases does not change). Sorting, fractions, transitions and warnings
are assembled here.
"""

from __future__ import annotations

import csv
import io
import itertools
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from .analysis import PHASE_AMOUNTS, TEMPERATURE_UNITS, CalculationRequest

#: Below this (phase mole fraction) a phase is considered absent.
PRESENT = 1e-8


@dataclass(frozen=True)
class PhaseState:
    """One composition set of an equilibrium."""

    phase: str
    moles: float  # moles of atoms, on the system basis
    composition: tuple[float, ...]  # mole fractions, in the order of ``system.elements``
    molar_mass: float  # g per mole of atoms of the phase


@dataclass(frozen=True)
class Equilibrium:
    temperature: float  # K
    states: tuple[PhaseState, ...]


@dataclass(frozen=True)
class PhaseSeries:
    name: str
    mole: tuple[float, ...]  # mole fraction of the phase at each temperature
    mass: tuple[float, ...]  # mass fraction of the phase at each temperature
    # Phase composition: one series per element (order of ``system.elements``),
    # with ``None`` at the temperatures where the phase is not part of the equilibrium.
    x: tuple[tuple[float | None, ...], ...] = ()  # mole fraction of the element in the phase
    w: tuple[tuple[float | None, ...], ...] = ()  # mass fraction; empty without molar masses


@dataclass(frozen=True)
class Transition:
    temperature: float  # K
    appears: tuple[str, ...]
    disappears: tuple[str, ...]


def resolve_options(
    request: CalculationRequest, amount: str | None, temperature_unit: str
) -> tuple[str, float]:
    """Amount basis and temperature offset requested from a result."""
    amount = amount or request.analysis.phase_amount
    if amount not in PHASE_AMOUNTS:
        raise ValueError(f"amount must be one of {PHASE_AMOUNTS}.")
    if temperature_unit not in TEMPERATURE_UNITS:
        raise ValueError(f"temperature_unit must be one of {tuple(TEMPERATURE_UNITS)}.")
    return amount, TEMPERATURE_UNITS[temperature_unit]


@dataclass(frozen=True)
class StepResult:
    """Amount and composition of each phase along the temperature axis.

    Temperatures may repeat: at an invariant reaction there is a vertical jump.
    """

    request: CalculationRequest
    temperatures: tuple[float, ...]  # K, in ascending order
    phases: tuple[PhaseSeries, ...]
    transitions: tuple[Transition, ...] = ()
    warnings: tuple[str, ...] = ()
    elapsed: float = 0.0  # s

    @property
    def phase_names(self) -> list[str]:
        return [series.name for series in self.phases]

    def phase(self, name: str) -> PhaseSeries:
        for series in self.phases:
            if series.name == name.upper():
                return series
        raise ValueError(f"Phase {name!r} is not in the result: {', '.join(self.phase_names)}.")

    def composition(self, phase: str, amount: str | None = None) -> dict[str, tuple]:
        """Fraction of each element inside a phase, per temperature.

        ``amount`` chooses the basis (``"mole"`` or ``"mass"``); ``None`` marks the
        temperatures where the phase does not exist.
        """
        amount, _ = resolve_options(self.request, amount, "K")
        series = self.phase(phase)
        columns = series.x if amount == "mole" else series.w
        if not columns:
            raise ValueError("This result has no phase compositions on that basis.")
        return dict(zip(self.request.system.elements, columns, strict=True))

    def table(
        self, amount: str | None = None, temperature_unit: str = "C", phase: str | None = None
    ) -> list[list]:
        """Header followed by one row per temperature.

        Without ``phase``, the amount of each phase. With ``phase``, its composition,
        only at the temperatures where it exists.
        """
        amount, offset = resolve_options(self.request, amount, temperature_unit)
        if phase is None:
            names = self.phase_names
            columns = [getattr(series, amount) for series in self.phases]
        else:
            composition = self.composition(phase, amount)
            prefix = "x" if amount == "mole" else "w"
            names = [f"{prefix}_{element}" for element in composition]
            columns = list(composition.values())
        rows = [
            [t - offset, *(c[i] for c in columns)]
            for i, t in enumerate(self.temperatures)
            if any(c[i] is not None for c in columns)
        ]
        return [[f"T_{temperature_unit}", *names], *rows]

    def to_csv(
        self,
        path=None,
        amount: str | None = None,
        temperature_unit: str = "C",
        phase: str | None = None,
    ) -> str:
        buffer = io.StringIO()
        rows = self.table(amount, temperature_unit, phase)
        csv.writer(buffer, lineterminator="\n").writerows(rows)
        if path is not None:
            with open(path, "w", encoding="utf-8", newline="") as stream:
                stream.write(buffer.getvalue())
        return buffer.getvalue()

    def to_dataframe(
        self, amount: str | None = None, temperature_unit: str = "C", phase: str | None = None
    ):
        import pandas

        header, *rows = self.table(amount, temperature_unit, phase)
        return pandas.DataFrame(rows, columns=header)

    def plot(
        self,
        amount: str | None = None,
        temperature_unit: str = "C",
        ax=None,
        phase: str | None = None,
    ):
        """Matplotlib plot; returns the ``Axes`` for further adjustments.

        Without ``phase``, the amount of each phase; with ``phase``, its composition.
        """
        import matplotlib.pyplot as plt

        amount, offset = resolve_options(self.request, amount, temperature_unit)
        basis = "Mole" if amount == "mole" else "Mass"
        system = "-".join(el.title() for el in self.request.system.elements)
        if phase is None:
            curves = {series.name: getattr(series, amount) for series in self.phases}
            label, title = f"{basis} fraction of phase", system
        else:
            curves = {
                element.title(): values
                for element, values in self.composition(phase, amount).items()
                if any(values)
            }
            label = f"{basis} fraction in phase"
            title = f"{system}: composition of {phase.upper()}"
        if ax is None:
            _, ax = plt.subplots(figsize=(8, 5))
        x = [t - offset for t in self.temperatures]
        for name, values in curves.items():
            y = [float("nan") if value is None else value for value in values]
            ax.plot(x, y, label=name, linewidth=2)
        degrees = "°C" if temperature_unit == "C" else "K"
        ax.set_xlabel(f"Temperature ({degrees})")
        ax.set_ylabel(label)
        ax.set_ylim(0, 1.02 if phase is None else None)
        ax.set_title(title)
        ax.legend(loc="center left", bbox_to_anchor=(1.01, 0.5), frameon=False)
        return ax

    def to_dict(self) -> dict:
        data = asdict(self)
        data["request"] = self.request.to_dict()
        return data


def build_step_result(
    request: CalculationRequest,
    segments: Sequence[Sequence[Equilibrium]],
    warnings: Sequence[str] = (),
    elapsed: float = 0.0,
    element_masses: Sequence[float] = (),
) -> StepResult:
    """Assembles the result. ``element_masses`` follows the order of ``system.elements``."""
    ordered = [sorted(s, key=lambda e: e.temperature) for s in segments if s]
    if not ordered:
        raise ValueError("No equilibrium was calculated.")
    ordered.sort(key=lambda s: (s[0].temperature, s[-1].temperature))
    # Stable sort: at the same temperature, the segment from below comes first.
    points = sorted(
        ((e, index) for index, segment in enumerate(ordered) for e in segment),
        key=lambda item: item[0].temperature,
    )
    labels = label_composition_sets([e for e, _ in points])

    names = sorted({name for row in labels for name in row}, key=_label_order)
    mole = {name: [0.0] * len(points) for name in names}
    mass = {name: [0.0] * len(points) for name in names}
    elements = range(len(request.system.elements))
    x = {name: [[None] * len(points) for _ in elements] for name in names}
    w = {name: [[None] * len(points) for _ in elements] for name in names}
    for i, ((equilibrium, _), row) in enumerate(zip(points, labels, strict=True)):
        amounts = [max(s.moles, 0.0) for s in equilibrium.states]
        weights = [n * s.molar_mass for n, s in zip(amounts, equilibrium.states, strict=True)]
        total_moles, total_mass = sum(amounts), sum(weights)
        for name, n, weight, state in zip(row, amounts, weights, equilibrium.states, strict=True):
            mole[name][i] = n / total_moles if total_moles else 0.0
            mass[name][i] = weight / total_mass if total_mass else 0.0
            for e, fraction in zip(elements, state.composition, strict=True):
                x[name][e][i] = fraction
            if element_masses:
                parts = [f * m for f, m in zip(state.composition, element_masses, strict=True)]
                for e, part in enumerate(parts):
                    w[name][e][i] = part / sum(parts)

    present = [name for name in names if max(mole[name]) > PRESENT]
    present_per_segment: list[set[str]] = [set() for _ in ordered]
    for i, (_, segment) in enumerate(points):
        present_per_segment[segment].update(n for n in present if mole[n][i] > PRESENT)

    transitions = []
    for index in range(1, len(ordered)):
        before, after = present_per_segment[index - 1], present_per_segment[index]
        if before == after:
            continue
        temperature = (ordered[index - 1][-1].temperature + ordered[index][0].temperature) / 2
        transitions.append(
            Transition(temperature, tuple(sorted(after - before)), tuple(sorted(before - after)))
        )

    temperatures = tuple(e.temperature for e, _ in points)
    return StepResult(
        request=request,
        temperatures=temperatures,
        phases=tuple(
            PhaseSeries(
                n,
                tuple(mole[n]),
                tuple(mass[n]),
                tuple(map(tuple, x[n])),
                tuple(map(tuple, w[n])) if element_masses else (),
            )
            for n in present
        ),
        transitions=tuple(transitions),
        warnings=(*warnings, *_coverage_warnings(request, temperatures)),
        elapsed=elapsed,
    )


def _label_order(label: str) -> tuple[str, int]:
    name, _, number = label.partition("#")
    return name, int(number or 1)


def label_composition_sets(equilibria: Sequence[Equilibrium]) -> list[list[str]]:
    """Names each composition set, keeping its identity across miscibility gaps.

    When the same phase appears more than once (``PHASE``, ``PHASE#2``), each set
    inherits the name of the one with the closest composition seen so far.
    """
    known: dict[str, list[tuple[float, ...]]] = {}  # last composition of each name
    rows = []
    for equilibrium in equilibria:
        row = [""] * len(equilibrium.states)
        for phase in {s.phase for s in equilibrium.states}:
            members = [i for i, s in enumerate(equilibrium.states) if s.phase == phase]
            seen = known.setdefault(phase, [])
            pairs = sorted(
                (_distance(equilibrium.states[i].composition, composition), i, slot)
                for i in members
                for slot, composition in enumerate(seen)
            )
            assigned: dict[int, int] = {}
            for _, i, slot in pairs:
                if i not in assigned and slot not in assigned.values():
                    assigned[i] = slot
            for i in members:
                if i not in assigned:
                    assigned[i] = len(seen)
                    seen.append(equilibrium.states[i].composition)
                slot = assigned[i]
                seen[slot] = equilibrium.states[i].composition
                row[i] = phase if slot == 0 else f"{phase}#{slot + 1}"
        rows.append(row)
    return rows


def _distance(a: Sequence[float], b: Sequence[float]) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b, strict=True))


def _coverage_warnings(request: CalculationRequest, temperatures: Sequence[float]) -> list[str]:
    axis = request.analysis.axis
    limit = 2.5 * axis.step
    warnings = []
    gaps = []
    if temperatures[0] - axis.start > limit:
        gaps.append((axis.start, temperatures[0]))
    gaps += [(a, b) for a, b in itertools.pairwise(temperatures) if b - a > limit]
    if axis.stop - temperatures[-1] > limit:
        gaps.append((temperatures[-1], axis.stop))
    for low, high in gaps:
        warnings.append(
            f"No result between {low - 273.15:.1f} and {high - 273.15:.1f} °C "
            f"({low:.1f} to {high:.1f} K). Try another step or review the phases."
        )
    return warnings
