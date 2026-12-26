"""Result of a material-to-material section (isopleth), independent of the library that
produced it.

The section is made of:

* **lines** where one phase has zero amount (ZPF lines): crossing one, that phase appears or
  disappears. Unlike in a binary diagram, the tie-lines are not in the plane of the section;
* **invariants:** horizontal segments at a temperature where phases react.
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass

from .analysis import CalculationRequest
from .diagram import phase_style
from .results import resolve_options


@dataclass(frozen=True)
class ZeroLine:
    """One ZPF line."""

    zero_phase: str  # the phase with zero amount along the line
    phases: tuple[str, ...]  # the other phases in equilibrium
    temperatures: tuple[float, ...]  # K
    x: tuple[float, ...]  # mole fraction of material B
    w: tuple[float, ...]  # mass fraction of material B


@dataclass(frozen=True)
class IsoplethInvariant:
    temperature: float  # K
    phases: tuple[str, ...]
    x: tuple[float, float]  # ends of the segment, mole fraction of material B
    w: tuple[float, float]


@dataclass(frozen=True)
class IsoplethResult:
    request: CalculationRequest
    lines: tuple[ZeroLine, ...]
    invariants: tuple[IsoplethInvariant, ...] = ()
    warnings: tuple[str, ...] = ()
    elapsed: float = 0.0  # s

    @property
    def phase_names(self) -> list[str]:
        names = {name for line in self.lines for name in (line.zero_phase, *line.phases)}
        names.update(name for invariant in self.invariants for name in invariant.phases)
        return sorted(names)

    def material_label(self, side: str) -> str:
        """``"a"`` or ``"b"``, e.g. ``Fe-18Cr-8Ni``."""
        analysis = self.request.analysis
        material = getattr(analysis, f"material_{side}")
        balance = getattr(analysis, f"balance_{side}")
        # A material without its balance element is named after its main one.
        head = balance if balance in material else max(material, key=material.get)
        parts = [head.title()]
        parts += [f"{100 * v:g}{el.title()}" for el, v in material.items() if el != head]
        return "-".join(parts)

    def _basis(self, amount: str | None) -> str:
        return amount or self.request.analysis.composition_basis

    def table(self, amount: str | None = None, temperature_unit: str = "C") -> list[list]:
        """Header followed by one row per point of the lines. ``amount`` is the basis of the
        fraction of material B (default: the one in which the materials were given)."""
        amount, offset = resolve_options(self.request, self._basis(amount), temperature_unit)
        prefix = "x" if amount == "mole" else "w"
        rows = [["line", "zero_phase", "other_phases", f"{prefix}_B", f"T_{temperature_unit}"]]
        for number, line in enumerate(self.lines, start=1):
            for fraction, temperature in zip(getattr(line, prefix), line.temperatures, strict=True):
                others = " + ".join(line.phases)
                rows.append([number, line.zero_phase, others, fraction, temperature - offset])
        return rows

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
        invariants: bool = True,
        x_range: tuple[float, float] | None = None,
    ):
        """Matplotlib plot of the section; returns the ``Axes`` for further adjustments.

        Lines are colored by the phase with zero amount. ``x_range`` shows part of the
        composition axis, as fractions in the basis of ``amount``.
        """
        import matplotlib.pyplot as plt

        amount, offset = resolve_options(self.request, self._basis(amount), temperature_unit)
        prefix = "x" if amount == "mole" else "w"
        if x_range is not None and not 0 <= x_range[0] < x_range[1] <= 1:
            raise ValueError("x_range needs two fractions between 0 and 1, in increasing order.")
        if ax is None:
            _, ax = plt.subplots(figsize=(8, 5.5))
        names = self.phase_names
        labelled: set[str] = set()
        for line in self.lines:
            label = None if line.zero_phase in labelled else line.zero_phase
            labelled.add(line.zero_phase)
            ax.plot(
                getattr(line, prefix),
                [t - offset for t in line.temperatures],
                label=label,
                linewidth=1.5,
                marker="o" if len(line.temperatures) == 1 else None,
                markersize=3,
                **phase_style(names.index(line.zero_phase)),
            )
        if invariants:
            for invariant in self.invariants:
                height = invariant.temperature - offset
                ax.plot(
                    getattr(invariant, prefix),
                    [height, height],
                    color="#333333",
                    linewidth=1,
                    zorder=2.5,
                )
        axis = self.request.analysis.axis
        a, b = self.material_label("a"), self.material_label("b")
        basis = "Mole" if amount == "mole" else "Mass"
        degrees = "°C" if temperature_unit == "C" else "K"
        ax.set_xlim(*(x_range or (0, 1)))
        ax.set_ylim(axis.start - offset, axis.stop - offset)
        ax.set_xlabel(f"{basis} fraction of {b}")
        ax.set_ylabel(f"Temperature ({degrees})")
        unit = "wt" if self.request.analysis.composition_basis == "mass" else "mol"
        ax.set_title(f"{a} to {b} ({unit} %)")
        ax.legend(
            title="Zero amount of",
            loc="center left",
            bbox_to_anchor=(1.01, 0.5),
            frameon=False,
            fontsize=8,
        )
        return ax

    def to_dict(self) -> dict:
        data = asdict(self)
        data["request"] = self.request.to_dict()
        return data


def build_isopleth(
    request: CalculationRequest,
    lines: Iterable[tuple],
    invariants: Iterable[tuple],
    molar_masses: Sequence[float],
    warnings: Sequence[str] = (),
    elapsed: float = 0.0,
) -> IsoplethResult:
    """Assembles the result. ``lines`` holds ``(zero_phase, other_phases, fractions, T)`` and
    ``invariants`` ``(fractions, T, phases)``, with the fractions of material B in the basis of
    the analysis. ``molar_masses`` are the mean atomic masses of materials A and B."""
    mass_basis = request.analysis.composition_basis == "mass"
    ma, mb = molar_masses

    def both(fraction: float) -> tuple[float, float]:
        """(mole, mass) fractions of material B."""
        f = min(max(float(fraction), 0.0), 1.0)
        if mass_basis:
            return (f / mb) / (f / mb + (1 - f) / ma), f
        return f, f * mb / (f * mb + (1 - f) * ma)

    found_lines = []
    for zero, others, fractions, temperatures in lines:
        points = [
            (both(f), float(t))
            for f, t in zip(fractions, temperatures, strict=True)
            if not (math.isnan(f) or math.isnan(t))
        ]
        if points:
            found_lines.append(
                ZeroLine(
                    zero,
                    tuple(others),
                    tuple(t for _, t in points),
                    tuple(f[0] for f, _ in points),
                    tuple(f[1] for f, _ in points),
                )
            )
    if not found_lines:
        raise ValueError("No phase boundary was calculated.")

    found: list[IsoplethInvariant] = []
    for fractions, temperatures, phases in invariants:
        ends = [both(min(fractions)), both(max(fractions))]
        temperature = float(temperatures[0])
        if ends[1][0] - ends[0][0] < 1e-6:
            continue
        if not any(
            abs(other.temperature - temperature) < 0.5 and set(other.phases) == set(phases)
            for other in found
        ):
            found.append(
                IsoplethInvariant(
                    temperature,
                    tuple(sorted(phases)),
                    (ends[0][0], ends[1][0]),
                    (ends[0][1], ends[1][1]),
                )
            )
    return IsoplethResult(request, tuple(found_lines), tuple(found), tuple(warnings), elapsed)
