"""Result of a calculation, independent of the library that produced it.

The backend only has to deliver the equilibria grouped into *segments* (sequences in
which the set of phases does not change). Sorting, fractions, transitions and warnings
are assembled here.
"""

from __future__ import annotations

import csv
import io
import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field

from .analysis import PHASE_AMOUNTS, TEMPERATURE_UNITS, CalculationRequest
from .variables import Expression, ExpressionError, Variable, evaluate, parse

#: Below this (phase mole fraction) a phase is considered absent.
PRESENT = 1e-8


@dataclass(frozen=True)
class PhaseState:
    """One composition set of an equilibrium."""

    phase: str
    moles: float  # moles of atoms, on the system basis
    composition: tuple[float, ...]  # mole fractions, in the order of ``system.elements``
    molar_mass: float  # g per mole of atoms of the phase
    #: "G", "H", "S", "CP" of the phase, per mole of its atoms.
    properties: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Equilibrium:
    temperature: float  # K
    states: tuple[PhaseState, ...]
    #: Of the system, per mole of atoms: "G", "H", "S", "CP", "MU(el)" and "AC(el)".
    properties: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class PhaseSeries:
    name: str
    mole: tuple[float, ...]  # mole fraction of the phase at each temperature
    mass: tuple[float, ...]  # mass fraction of the phase at each temperature
    # Phase composition: one series per element (order of ``system.elements``),
    # with ``None`` at the temperatures where the phase is not part of the equilibrium.
    x: tuple[tuple[float | None, ...], ...] = ()  # mole fraction of the element in the phase
    w: tuple[tuple[float | None, ...], ...] = ()  # mass fraction; empty without molar masses
    #: Properties of the phase, one series each, ``None`` where it is absent.
    properties: Mapping[str, tuple[float | None, ...]] = field(default_factory=dict)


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
    """Amount, composition and properties along the temperature axis.

    Temperatures may repeat: at an invariant reaction there is a vertical jump.
    """

    request: CalculationRequest
    temperatures: tuple[float, ...]  # K, in ascending order
    phases: tuple[PhaseSeries, ...]
    transitions: tuple[Transition, ...] = ()
    warnings: tuple[str, ...] = ()
    elapsed: float = 0.0  # s
    #: Properties of the system, one series each; see ``core.variables``.
    properties: Mapping[str, tuple[float | None, ...]] = field(default_factory=dict)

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

    def values(self, expression: str) -> tuple[float | None, ...]:
        """A variable or an expression over variables at each temperature, such as ``"H"``,
        ``"NP(FCC_A1)"`` or ``"X(FCC_A1,CR)/X(CR)"``; see ``core.variables``."""
        parsed = parse(expression)
        columns = [self._column(variable) for variable in parsed.variables]
        return evaluate(parsed, columns, len(self.temperatures))

    def variables(self) -> list[str]:
        """Variables available in this result (expressions may combine them)."""
        elements = self.request.system.elements
        names = ["T", "TC", *self.properties]
        names += [f"{kind}({el})" for kind in ("X", "W") for el in elements]
        for series in self.phases:
            names += [f"NP({series.name})", f"WP({series.name})"]
            names += [f"X({series.name},{el})" for el in elements if series.x]
            names += [f"W({series.name},{el})" for el in elements if series.w]
            names += [f"{kind}({series.name})" for kind in series.properties]
        return names

    def _column(self, variable: Variable) -> Sequence:
        name, arguments = variable.name, variable.arguments
        count = len(self.temperatures)
        per_phase = name in ("NP", "WP", "G", "H", "S", "CP") or len(arguments) == 2
        if arguments and per_phase:
            known = {*self.phase_names, *self.request.system.phases}
            if arguments[0] not in known:
                raise ExpressionError(
                    f"Phase {arguments[0]!r} is not in the result: {', '.join(self.phase_names)}."
                )
        if name == "T":
            return self.temperatures
        if name == "TC":
            return [t - 273.15 for t in self.temperatures]
        if name in ("NP", "WP"):
            phase = arguments[0]
            if phase not in self.phase_names and phase in self.request.system.phases:
                return [0.0] * count  # selected, but never stable
            return getattr(self.phase(phase), "mole" if name == "NP" else "mass")
        if name in ("X", "W"):
            element = self._element(arguments[-1])
            column = "x" if name == "X" else "w"
            if len(arguments) == 2:
                phase = arguments[0]
                if phase not in self.phase_names and phase in self.request.system.phases:
                    return [None] * count
                values = getattr(self.phase(phase), column)
                if values:
                    return values[element]
            elif all(getattr(series, column) for series in self.phases):
                amount = "mole" if name == "X" else "mass"
                return [
                    sum(
                        getattr(series, amount)[i] * (getattr(series, column)[element][i] or 0.0)
                        for series in self.phases
                    )
                    for i in range(count)
                ]
        elif name in ("MU", "AC"):
            self._element(arguments[0])
            key = f"{name}({arguments[0]})"
            if key in self.properties:
                return self.properties[key]
        elif arguments:
            phase = arguments[0]
            if phase not in self.phase_names and phase in self.request.system.phases:
                return [None] * count
            if name in self.phase(phase).properties:
                return self.phase(phase).properties[name]
        elif name in self.properties:
            return self.properties[name]
        raise ExpressionError(f"{variable} is not available in this result.")

    def _element(self, name: str) -> int:
        elements = self.request.system.elements
        if name not in elements:
            raise ExpressionError(f"Element {name!r} is not in the system: {', '.join(elements)}.")
        return elements.index(name)

    def curves(
        self, x: str = "T", y: Sequence[str] | str = (), temperature_unit: str = "C"
    ) -> tuple[tuple[str, tuple], list[tuple[str, tuple]]]:
        """``(label, values)`` of the x axis and of each y expression. An expression that is
        just ``T`` follows ``temperature_unit``."""
        _, offset = resolve_options(self.request, None, temperature_unit)

        def curve(text: str) -> tuple[Expression, str, tuple]:
            parsed = parse(text)
            values = self.values(text)
            if parsed.text == "T":
                return parsed, f"T_{temperature_unit}", tuple(v - offset for v in values)
            return parsed, parsed.text, values

        wanted = [y] if isinstance(y, str) else list(y)
        if not wanted:
            raise ExpressionError("Give at least one expression for the y axis.")
        return curve(x)[1:], [curve(text)[1:] for text in wanted]

    def table(
        self,
        amount: str | None = None,
        temperature_unit: str = "C",
        phase: str | None = None,
        columns: Sequence[str] | str | None = None,
    ) -> list[list]:
        """Header followed by one row per temperature.

        Without arguments, the amount of each phase. With ``phase``, its composition, only
        at the temperatures where it exists. With ``columns`` (variables or expressions),
        the temperature followed by them.
        """
        amount, offset = resolve_options(self.request, amount, temperature_unit)
        if columns is not None:
            (label, x), curves = self.curves("T", columns, temperature_unit)
            rows = [[t, *(values[i] for _, values in curves)] for i, t in enumerate(x)]
            return [[label, *(name for name, _ in curves)], *rows]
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
        columns: Sequence[str] | str | None = None,
    ) -> str:
        buffer = io.StringIO()
        rows = self.table(amount, temperature_unit, phase, columns)
        csv.writer(buffer, lineterminator="\n").writerows(rows)
        if path is not None:
            with open(path, "w", encoding="utf-8", newline="") as stream:
                stream.write(buffer.getvalue())
        return buffer.getvalue()

    def to_dataframe(
        self,
        amount: str | None = None,
        temperature_unit: str = "C",
        phase: str | None = None,
        columns: Sequence[str] | str | None = None,
    ):
        import pandas

        header, *rows = self.table(amount, temperature_unit, phase, columns)
        return pandas.DataFrame(rows, columns=header)

    def plot(
        self,
        amount: str | None = None,
        temperature_unit: str = "C",
        ax=None,
        phase: str | None = None,
        x: str | None = None,
        y: Sequence[str] | str | None = None,
    ):
        """Matplotlib plot; returns the ``Axes`` for further adjustments.

        Without arguments, the amount of each phase; with ``phase``, its composition. With
        ``y`` (one or more variables or expressions) and optionally ``x`` (default: the
        temperature), a plot with free axes.
        """
        if x is not None or y is not None:
            return self._plot_curves(x or "T", y or (), temperature_unit, ax)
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

    def _plot_curves(self, x: str, y: Sequence[str] | str, temperature_unit: str, ax):
        import matplotlib.pyplot as plt

        (x_name, x_values), curves = self.curves(x, y, temperature_unit)
        if ax is None:
            _, ax = plt.subplots(figsize=(8, 5))

        def label(text: str) -> str:
            if text.startswith("T_"):
                return f"Temperature ({'°C' if temperature_unit == 'C' else 'K'})"
            parsed = parse(text)
            return f"{parsed.description} ({parsed.unit})" if parsed.unit else parsed.description

        def gaps(values):
            return [math.nan if value is None else value for value in values]

        for name, values in curves:
            ax.plot(gaps(x_values), gaps(values), label=name, linewidth=2)
        ax.set_xlabel(label(x_name))
        ax.set_ylabel(label(curves[0][0]) if len(curves) == 1 else _shared_unit(curves))
        ax.set_title("-".join(el.title() for el in self.request.system.elements))
        if len(curves) > 1:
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

    system_names = list(dict.fromkeys(k for e, _ in points for k in e.properties))
    system = {k: [_finite(e.properties.get(k)) for e, _ in points] for k in system_names}
    system["M"] = [
        _finite(
            sum(max(s.moles, 0.0) * s.molar_mass for s in e.states)
            / (sum(max(s.moles, 0.0) for s in e.states) or math.nan)
        )
        for e, _ in points
    ]
    phase_properties: dict[str, dict[str, list]] = {name: {} for name in names}
    for i, ((equilibrium, _), row) in enumerate(zip(points, labels, strict=True)):
        for name, state in zip(row, equilibrium.states, strict=True):
            for key, value in state.properties.items():
                column = phase_properties[name].setdefault(key, [None] * len(points))
                column[i] = _finite(value)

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
                {k: tuple(column) for k, column in phase_properties[n].items()},
            )
            for n in present
        ),
        transitions=tuple(transitions),
        warnings=(*warnings, *_coverage_warnings(request, temperatures)),
        elapsed=elapsed,
        properties={k: tuple(column) for k, column in system.items()},
    )


def _finite(value: float | None) -> float | None:
    return float(value) if value is not None and math.isfinite(value) else None


def _shared_unit(curves: Sequence[tuple[str, tuple]]) -> str:
    """Y label for several curves: their unit, if they all have the same one."""
    units = {"K" if name.startswith("T_") else parse(name).unit for name, _ in curves}
    return units.pop() if len(units) == 1 else ""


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
