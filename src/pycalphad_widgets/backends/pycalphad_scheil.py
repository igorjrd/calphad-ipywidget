"""Scheil solidification: part of the pycalphad backend.

* Scheil-Gulliver: ``scheil`` package (``simulate_scheil_solidification``);
* liquidus and equilibrium solidification: ``Workspace``, point by point. The
  equilibrium function of ``scheil`` is not used because it drops the second composition
  set of a phase in miscibility gaps.
"""

from __future__ import annotations

import builtins
import contextlib
import math
import re
import sys
import threading
import time

from ..core.analysis import CalculationRequest
from ..core.results import Equilibrium, PhaseState
from ..core.solidification import ScheilResult, build_path
from .base import CalculationError, Progress

_PRESSURE = 101325.0  # fixed in the scheil package
_SEARCH_TOP, _SEARCH_BOTTOM, _SEARCH_STEP = 4500.0, 200.0, 100.0  # K
_TOLERANCE = 0.1  # K, liquidus and solidus bisections
_MAX_STEPS = 5000
_PROGRESS_INTERVAL = 0.3  # s
_REMAINING_LIQUID = re.compile(r"NL: ([0-9.]+(?:E[+-]?\d+)?)")


def run_scheil(
    dbf,
    request: CalculationRequest,
    fractions: dict,
    element_masses: list[float],
    progress: Progress | None = None,
) -> ScheilResult:
    started = time.perf_counter()
    analysis = request.analysis
    liquid = analysis.liquid_phase
    report = progress or (lambda *_: None)

    report("liquidus", -1.0, 0)
    equilibrium = _PointEquilibrium(dbf, request, fractions)

    def searching(temperature: float) -> Equilibrium:
        report("liquidus", -1.0, 0)
        return equilibrium(temperature)

    liquidus = _find_liquidus(searching, liquid)

    warnings: list[str] = []
    steps = _scheil_steps(dbf, request, fractions, element_masses, liquidus, report, warnings)
    path = build_path(steps, liquid, element_masses, incremental=True)

    equilibrium_path = None
    if analysis.compare_equilibrium:
        steps = _equilibrium_steps(equilibrium, liquid, liquidus, analysis.step, report, warnings)
        equilibrium_path = build_path(steps, liquid, element_masses, incremental=False)

    return ScheilResult(
        request=request,
        liquidus=liquidus,
        scheil=path,
        equilibrium=equilibrium_path,
        warnings=tuple(warnings),
        elapsed=time.perf_counter() - started,
    )


class _PointEquilibrium:
    """Equilibrium of the alloy at one temperature."""

    def __init__(self, dbf, request: CalculationRequest, fractions: dict):
        from scheil.ordering import create_ordering_records

        self.dbf = dbf
        self.system = request.system
        self.fractions = fractions
        records = create_ordering_records(dbf, request.system.components, request.system.phases)
        self.ordering = {record.ordered_phase_name: record for record in records}
        # A single Workspace: when conditions change, models and records are reused.
        self.workspace = None

    def __call__(self, temperature: float) -> Equilibrium:
        from pycalphad import Workspace
        from pycalphad import variables as v

        from .pycalphad_backend import phase_state

        conditions = {v.T: temperature, v.P: _PRESSURE, v.N: 1.0, **self.fractions}
        if self.workspace is None:
            self.workspace = Workspace(
                self.dbf, self.system.components, list(self.system.phases), conditions
            )
        else:
            self.workspace.conditions = conditions
        workspace = self.workspace
        states = []
        for composition_set in workspace.get_composition_sets():
            state = phase_state(composition_set, self.system.elements)
            record = self.ordering.get(state.phase)
            if record is not None:
                # Same convention as Scheil: a disordered configuration gets the disordered name.
                skip = len(composition_set.phase_record.state_variables)
                if record.is_disordered(composition_set.dof[skip:]):
                    state = PhaseState(
                        record.disordered_phase_name,
                        state.moles,
                        state.composition,
                        state.molar_mass,
                    )
            states.append(state)
        return Equilibrium(temperature, tuple(states))


def _all_liquid(equilibrium: Equilibrium, liquid: str) -> bool:
    return bool(equilibrium.states) and all(s.phase == liquid for s in equilibrium.states)


def _has_liquid(equilibrium: Equilibrium, liquid: str) -> bool:
    return any(s.phase == liquid for s in equilibrium.states)


def _find_liquidus(equilibrium, liquid: str) -> float:
    """Lowest temperature at which the alloy is still fully liquid.

    Comes down from high temperature (where there may be gas) until it finds pure liquid
    and then the first point that no longer is; bisection refines the interval.
    """
    lowest = None
    temperature = _SEARCH_TOP
    while temperature >= _SEARCH_BOTTOM:
        if _all_liquid(equilibrium(temperature), liquid):
            lowest = temperature
        elif lowest is not None:
            break
        temperature -= _SEARCH_STEP
    else:
        raise CalculationError(
            f"Liquidus not found between {_SEARCH_BOTTOM:.0f} and {_SEARCH_TOP:.0f} K. "
            f"Check that {liquid} is the liquid phase, and check the composition."
        )
    low, high = temperature, lowest
    while high - low > _TOLERANCE:
        middle = (low + high) / 2
        if _all_liquid(equilibrium(middle), liquid):
            high = middle
        else:
            low = middle
    return high


_readers = threading.local()


def _scheil_print(*args, sep=" ", end="\n", file=None, flush=False) -> None:
    """Stands in for ``print`` inside ``scheil.simulate``, per thread."""
    reader = getattr(_readers, "current", None)
    if reader is None:
        builtins.print(*args, sep=sep, end=end, file=file, flush=flush)
    else:
        reader.write(sep.join(map(str, args)) + end)


@contextlib.contextmanager
def _reading_progress(report):
    """Captures the ``verbose`` output of scheil without touching ``sys.stdout``, which is
    shared with the rest of the notebook."""
    sys.modules["scheil.simulate"].print = _scheil_print
    _readers.current = _ProgressReader(report)
    try:
        yield
    finally:
        _readers.current = None


class _ProgressReader:
    """Reads progress from the ``verbose`` output of scheil, which offers no other hook.

    If the format changes, only the progress bar stops advancing.
    """

    def __init__(self, report):
        self.report = report
        self.points = 0
        self.reported = 0.0

    def write(self, text: str) -> int:
        for match in _REMAINING_LIQUID.finditer(text):
            self.points += 1
            if time.perf_counter() - self.reported > _PROGRESS_INTERVAL:
                self.reported = time.perf_counter()
                self.report("scheil", min(max(1.0 - float(match[1]), 0.0), 1.0), self.points)
        return len(text)


def _scheil_steps(dbf, request, fractions, element_masses, liquidus, report, warnings):
    from scheil import simulate_scheil_solidification

    analysis = request.analysis
    liquid = analysis.liquid_phase
    report("scheil", 0.0, 0)
    try:
        with _reading_progress(report):
            result = simulate_scheil_solidification(
                dbf,
                request.system.components,
                list(request.system.phases),
                fractions,
                liquidus,
                step_temperature=analysis.step,
                liquid_phase_name=liquid,
                stop=analysis.stop_liquid,
                verbose=True,
            )
    except Exception as error:
        raise CalculationError(
            f"The Scheil simulation failed ({type(error).__name__}: {error}). A miscibility "
            "gap in the liquid, for example, is not supported."
        ) from error

    elements = request.system.elements

    def state(name: str, moles: float, index: int) -> PhaseState | None:
        values = result.phase_compositions.get(name)
        if values is None:
            return None
        composition = tuple(float(values[el][index]) if el in values else 0.0 for el in elements)
        if not all(math.isfinite(c) for c in composition):
            return None
        molar_mass = sum(c * m for c, m in zip(composition, element_masses, strict=True))
        return PhaseState(name, moles, composition, molar_mass)

    steps = []
    # Index 0 is only the initial placeholder of scheil (no equilibrium computed).
    for i in range(1, len(result.temperatures)):
        states = [state(liquid, result.fraction_liquid[i], i)]
        states += [
            state(name, float(amounts[i]), i)
            for name, amounts in result.phase_amounts.items()
            if amounts[i] > 0
        ]
        steps.append(Equilibrium(float(result.temperatures[i]), tuple(s for s in states if s)))

    if not result.converged and len(result.fraction_solid) > 1:
        jump = result.fraction_solid[-1] - result.fraction_solid[-2]
        if jump > 1e-3:
            warnings.append(
                f"Scheil: below {result.temperatures[-1] - 273.15:.1f} °C there is no stable "
                f"liquid anymore; the remaining {jump:.1%} was assigned at once to the phases "
                "of that point (expected at an invariant reaction, such as a eutectic)."
            )
    return steps


def _equilibrium_steps(equilibrium, liquid, liquidus, step, report, warnings):
    """Cools in equilibrium until the liquid is gone and refines the solidus."""
    steps = []
    temperature = liquidus
    reported = 0.0
    while temperature > _SEARCH_BOTTOM and len(steps) < _MAX_STEPS:
        point = equilibrium(temperature)
        if point.states and not _has_liquid(point, liquid):
            low, high = temperature, temperature + step
            while high - low > _TOLERANCE:
                middle = (low + high) / 2
                trial = equilibrium(middle)
                if _has_liquid(trial, liquid):
                    high = middle
                else:
                    low, point = middle, trial
            steps.append(point)
            return steps
        if point.states:  # no states: the point did not converge
            steps.append(point)
            if time.perf_counter() - reported > _PROGRESS_INTERVAL:
                reported = time.perf_counter()
                remaining = sum(s.moles for s in point.states if s.phase == liquid)
                report("equilibrium", min(max(1.0 - remaining, 0.0), 1.0), len(steps))
        temperature -= step
    warnings.append("Equilibrium: liquid still present at the end of the search; no solidus.")
    return steps
