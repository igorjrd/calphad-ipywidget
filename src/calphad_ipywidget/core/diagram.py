"""Result of a phase diagram (binary or ternary isothermal section), independent of the
library that produced it.

A diagram is made of:

* **boundaries:** lines along which two phases are in equilibrium. Each point holds the
  composition of both phases at the same temperature, that is, a tie-line;
* **invariants:** three phases in equilibrium: a horizontal line in a binary, a tie-triangle
  in an isothermal section.
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from .analysis import CalculationRequest
from .results import resolve_options

#: Phase colors in a fixed order; beyond them, the line style tells phases apart.
PHASE_COLORS = (
    "#257de0",
    "#f47230",
    "#00b894",
    "#f2a600",
    "#ee7fac",
    "#008a17",
    "#6a4ce2",
    "#ec4647",
)
_LINE_STYLES = ("-", "--", ":")
_TIELINES = 25  # about how many tie-lines are drawn per boundary
_HEIGHT = math.sqrt(3) / 2


def phase_style(index: int) -> dict:
    return {
        "color": PHASE_COLORS[index % len(PHASE_COLORS)],
        "linestyle": _LINE_STYLES[index // len(PHASE_COLORS) % len(_LINE_STYLES)],
    }


def triangle(x: float, y: float) -> tuple[float, float]:
    """Position in an equilateral triangle: origin at bottom left, ``x`` towards the bottom
    right corner and ``y`` towards the top one."""
    return x + y / 2, y * _HEIGHT


@dataclass(frozen=True)
class PhasePoint:
    """One phase at one point: fraction of each element, in the order of ``system.elements``."""

    phase: str
    composition: tuple[float, ...]  # mole fractions


@dataclass(frozen=True)
class PhaseEquilibrium:
    """Phases in equilibrium at one temperature, as delivered by the backend."""

    temperature: float  # K
    phases: tuple[PhasePoint, ...]


@dataclass(frozen=True)
class Side:
    """One of the two phases along a boundary."""

    phase: str
    x: tuple[tuple[float, ...], ...]  # mole fraction, [element][point]
    w: tuple[tuple[float, ...], ...]  # mass fraction, [element][point]


@dataclass(frozen=True)
class Boundary:
    temperatures: tuple[float, ...]  # K
    sides: tuple[Side, Side]


@dataclass(frozen=True)
class Invariant:
    temperature: float  # K
    phases: tuple[str, ...]
    x: tuple[tuple[float, ...], ...]  # mole fraction, [phase][element]
    w: tuple[tuple[float, ...], ...]


@dataclass(frozen=True)
class DiagramResult:
    request: CalculationRequest
    boundaries: tuple[Boundary, ...]
    invariants: tuple[Invariant, ...] = ()
    warnings: tuple[str, ...] = ()
    elapsed: float = 0.0  # s

    @property
    def kind(self) -> str:
        return self.request.analysis.kind

    @property
    def phase_names(self) -> list[str]:
        names = {side.phase for boundary in self.boundaries for side in boundary.sides}
        names.update(name for invariant in self.invariants for name in invariant.phases)
        return sorted(names)

    def table(self, amount: str | None = None, temperature_unit: str = "C") -> list[list]:
        """Header followed by one row per tie-line: boundary number, temperature and, for
        each of the two phases, its name and composition."""
        amount, offset = resolve_options(self.request, amount, temperature_unit)
        prefix = "x" if amount == "mole" else "w"
        elements = self.request.system.elements
        header = ["boundary", f"T_{temperature_unit}"]
        for side in (1, 2):
            header += [f"phase_{side}", *(f"{prefix}_{el}_{side}" for el in elements)]
        rows = []
        for number, boundary in enumerate(self.boundaries, start=1):
            for i, temperature in enumerate(boundary.temperatures):
                row = [number, temperature - offset]
                for side in boundary.sides:
                    columns = getattr(side, prefix)
                    row += [side.phase, *(column[i] for column in columns)]
                rows.append(row)
        return [header, *rows]

    def invariant_table(self, amount: str | None = None, temperature_unit: str = "C") -> list[list]:
        """One row per three-phase equilibrium, with the composition of each phase."""
        amount, offset = resolve_options(self.request, amount, temperature_unit)
        prefix = "x" if amount == "mole" else "w"
        elements = self.request.system.elements
        header = [f"T_{temperature_unit}"]
        for number in (1, 2, 3):
            header += [f"phase_{number}", *(f"{prefix}_{el}_{number}" for el in elements)]
        rows = []
        for invariant in self.invariants:
            row = [invariant.temperature - offset]
            for name, composition in zip(invariant.phases, getattr(invariant, prefix), strict=True):
                row += [name, *composition]
            rows.append(row)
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
        tielines: bool = True,
        invariants: bool = True,
        x_range: tuple[float, float] | None = None,
    ):
        """Matplotlib plot of the diagram; returns the ``Axes`` for further adjustments.

        ``x_range`` shows part of the composition axis of a binary, as fractions in the basis
        of ``amount``. The diagram is not recalculated.
        """
        import matplotlib.pyplot as plt

        amount, offset = resolve_options(self.request, amount, temperature_unit)
        prefix = "x" if amount == "mole" else "w"
        analysis = self.request.analysis
        elements = self.request.system.elements
        ternary = self.kind == "ternary"
        if x_range is not None:
            if ternary:
                raise ValueError("x_range applies to binary diagrams only.")
            if not 0 <= x_range[0] < x_range[1] <= 1:
                raise ValueError(
                    "x_range needs two fractions between 0 and 1, in increasing order."
                )
        if ax is None:
            _, ax = plt.subplots(figsize=(8, 6.5) if ternary else (8, 5.5))
        i = elements.index(analysis.x_element)
        j = elements.index(analysis.y_element) if ternary else None

        def position(composition: Sequence[float], temperature: float) -> tuple[float, float]:
            if ternary:
                return triangle(composition[i], composition[j])
            return composition[i], temperature - offset

        names = self.phase_names
        labelled: set[str] = set()
        for boundary in self.boundaries:
            ends = []
            for side in boundary.sides:
                columns = getattr(side, prefix)
                points = [
                    position([column[k] for column in columns], temperature)
                    for k, temperature in enumerate(boundary.temperatures)
                ]
                ends.append(points)
                x, y = zip(*points, strict=True)
                label = None if side.phase in labelled else side.phase
                labelled.add(side.phase)
                style = phase_style(names.index(side.phase))
                marker = "o" if len(points) == 1 else None
                ax.plot(x, y, label=label, linewidth=1.8, marker=marker, markersize=3, **style)
            if tielines:
                stride = max(1, len(boundary.temperatures) // _TIELINES)
                for first, second in list(zip(*ends, strict=True))[::stride]:
                    ax.plot(
                        *zip(first, second, strict=True), color="#9aa5b1", linewidth=0.4, zorder=1
                    )
        if invariants:
            for invariant in self.invariants:
                points = [position(c, invariant.temperature) for c in getattr(invariant, prefix)]
                if ternary:
                    points.append(points[0])
                else:
                    points.sort()
                ax.plot(*zip(*points, strict=True), color="#333333", linewidth=1, zorder=2.5)

        basis = "Mole" if amount == "mole" else "Mass"
        system = "-".join(el.title() for el in elements)
        if ternary:
            degrees = "°C" if temperature_unit == "C" else "K"
            ax.plot(
                *zip((0, 0), (1, 0), (0.5, _HEIGHT), (0, 0), strict=True),
                color="#333333",
                linewidth=1,
            )
            for text, xy, align in (
                (analysis.other, (0, -0.04), "right"),
                (analysis.x_element, (1, -0.04), "left"),
                (analysis.y_element, (0.5, _HEIGHT + 0.025), "center"),
            ):
                ax.text(*xy, text.title(), ha=align, fontweight="bold")
            ax.set_aspect("equal")
            ax.set_xlim(-0.08, 1.08)
            ax.set_ylim(-0.09, _HEIGHT + 0.08)
            ax.axis("off")
            temperature = analysis.temperature - offset
            ax.set_title(
                f"{system}: isothermal section at {temperature:g} {degrees} "
                f"({basis.lower()} fraction)"
            )
        else:
            degrees = "°C" if temperature_unit == "C" else "K"
            ax.set_xlim(*(x_range or (0, 1)))
            ax.set_ylim(analysis.axis.start - offset, analysis.axis.stop - offset)
            ax.set_xlabel(f"{basis} fraction of {analysis.x_element.title()}")
            ax.set_ylabel(f"Temperature ({degrees})")
            ax.set_title(f"{system} phase diagram")
        ax.legend(loc="center left", bbox_to_anchor=(1.01, 0.5), frameon=False, fontsize=8)
        return ax

    def to_dict(self) -> dict:
        data = asdict(self)
        data["request"] = self.request.to_dict()
        return data


def build_diagram(
    request: CalculationRequest,
    lines: Sequence[Sequence[PhaseEquilibrium]],
    triples: Sequence[PhaseEquilibrium],
    element_masses: Sequence[float],
    warnings: Sequence[str] = (),
    elapsed: float = 0.0,
) -> DiagramResult:
    """Assembles the result. ``lines`` are sequences of two-phase equilibria and ``triples``
    three-phase ones; ``element_masses`` follows the order of ``system.elements``."""
    count = len(request.system.elements)

    def mass(composition: Sequence[float]) -> tuple[float, ...]:
        parts = [x * m for x, m in zip(composition, element_masses, strict=True)]
        return tuple(part / sum(parts) for part in parts)

    boundaries = []
    for line in lines:
        if not line:
            continue
        sides = []
        for k in (0, 1):
            compositions = [point.phases[k].composition for point in line]
            masses = [mass(c) for c in compositions]
            sides.append(
                Side(
                    line[0].phases[k].phase,
                    tuple(tuple(c[e] for c in compositions) for e in range(count)),
                    tuple(tuple(c[e] for c in masses) for e in range(count)),
                )
            )
        boundaries.append(Boundary(tuple(point.temperature for point in line), tuple(sides)))
    if not boundaries:
        raise ValueError("No phase boundary was calculated.")

    invariants: list[Invariant] = []
    for triple in sorted(triples, key=lambda t: -t.temperature):
        names = tuple(p.phase for p in triple.phases)
        x = tuple(p.composition for p in triple.phases)
        if not any(_same_invariant(found, triple.temperature, names, x) for found in invariants):
            invariants.append(Invariant(triple.temperature, names, x, tuple(mass(c) for c in x)))
    warnings = (*warnings, *_gap_warnings(request, boundaries, invariants))
    return DiagramResult(request, tuple(boundaries), tuple(invariants), warnings, elapsed)


def loose_ends(
    request: CalculationRequest,
    boundaries: Sequence[Boundary],
    invariants: Sequence[Invariant],
) -> list[tuple[Boundary, int]]:
    """Boundary ends that lead nowhere, a sign that part of the diagram is missing.

    A boundary is expected to end at a temperature limit, at an edge of the composition
    space, where its two phases become alike (critical or congruent point), at a
    three-phase equilibrium or on another boundary between the same compositions.
    """
    analysis = request.analysis
    near_x = 1.5 * analysis.composition_step
    binary = analysis.kind == "binary"
    near_t = 1.5 * analysis.axis.step if binary else 0.0
    elements = range(len(request.system.elements))

    def at(boundary: Boundary, k: int) -> tuple[float, list, list]:
        first, second = ([side.x[e][k] for e in elements] for side in boundary.sides)
        return boundary.temperatures[k], first, second

    def alike(a, b) -> bool:
        return all(abs(p - q) <= near_x for p, q in zip(a, b, strict=True))

    def closed(index: int, k: int) -> bool:
        temperature, first, second = at(boundaries[index], k)
        if binary:
            axis = analysis.axis
            if temperature - axis.start <= near_t or axis.stop - temperature <= near_t:
                return True
        elif any(first[e] <= near_x and second[e] <= near_x for e in elements):
            return True
        if alike(first, second):
            return True
        for invariant in invariants:
            if binary and abs(invariant.temperature - temperature) > near_t:
                continue
            if all(any(alike(side, other) for other in invariant.x) for side in (first, second)):
                return True
        for number, other in enumerate(boundaries):
            if number == index:
                continue
            for j, t in enumerate(other.temperatures):
                if abs(t - temperature) <= near_t:
                    _, a, b = at(other, j)
                    if (alike(first, a) and alike(second, b)) or (
                        alike(first, b) and alike(second, a)
                    ):
                        return True
        return False

    return [
        (boundary, k)
        for index, boundary in enumerate(boundaries)
        for k in sorted({0, len(boundary.temperatures) - 1})
        if not closed(index, k)
    ]


def _gap_warnings(request, boundaries, invariants) -> list[str]:
    ends = loose_ends(request, boundaries, invariants)
    if not ends:
        return []
    analysis = request.analysis
    element = request.system.elements.index(analysis.x_element)
    places = []
    for boundary, k in ends[:3]:
        pair = " + ".join(side.phase for side in boundary.sides)
        x = " and ".join(f"{side.x[element][k]:.2f}" for side in boundary.sides)
        where = f"x({analysis.x_element.title()}) = {x}"
        if analysis.kind == "binary":
            where = f"{boundary.temperatures[k] - 273.15:.0f} °C, {where}"
        places.append(f"{pair} at {where}")
    more = f" and {len(ends) - 3} more" if len(ends) > 3 else ""
    message = (
        "The diagram may be incomplete: a boundary stops without reaching a limit or another "
        f"equilibrium ({'; '.join(places)}{more}). Excluding redundant phases or changing the "
        "steps often helps."
    )
    return [message]


def _same_invariant(found: Invariant, temperature, names, x) -> bool:
    if abs(found.temperature - temperature) > 0.5 or sorted(found.phases) != sorted(names):
        return False
    mine, theirs = sorted(x), sorted(found.x)
    return all(
        abs(a - b) < 5e-3
        for p, q in zip(mine, theirs, strict=True)
        for a, b in zip(p, q, strict=True)
    )
