"""Phase diagrams: part of the pycalphad backend.

Binary diagrams and ternary isothermal sections are mapped with
``pycalphad.mapping.TielineStrategy``. Surface used: ``generate_automatic_starting_points``,
``iterate``, ``zpf_lines`` and ``node_queue.nodes``, with their composition sets.
"""

from __future__ import annotations

import time

from ..core.analysis import CalculationRequest
from ..core.diagram import DiagramResult, PhaseEquilibrium, PhasePoint, build_diagram
from .base import CalculationError, Progress

_MAX_ITERATIONS = 200_000
_PROGRESS_INTERVAL = 0.3  # s


def run_diagram(
    dbf, request: CalculationRequest, element_masses: list[float], progress: Progress | None = None
) -> DiagramResult:
    from pycalphad.mapping import TielineStrategy

    started = time.perf_counter()
    report = progress or (lambda *_: None)
    report("starting_points", -1.0, 0)
    strategy = TielineStrategy(
        dbf, request.system.components, list(request.system.phases), _conditions(request)
    )
    # Equivalent to ``do_map()``, step by step, so that progress can be reported.
    strategy.generate_automatic_starting_points()
    warnings: list[str] = []
    reported = 0.0
    for _ in range(_MAX_ITERATIONS):
        if strategy.iterate():
            break
        if time.perf_counter() - reported > _PROGRESS_INTERVAL:
            reported = time.perf_counter()
            # How much is left to map is not known in advance.
            report("diagram", -1.0, sum(len(line.points) for line in strategy.zpf_lines))
    else:
        warnings.append("Calculation stopped at the iteration limit; partial result.")

    elements = request.system.elements
    lines = []
    for line in strategy.zpf_lines:
        points = [
            _equilibrium(point, elements)
            for point in line.points
            if len(point.stable_composition_sets) == 2
        ]
        if points:
            lines.append(points)
    if not lines:
        raise CalculationError(
            "pycalphad found no two-phase region. Check the selected phases and the "
            "temperature range."
        )
    triples = [
        _equilibrium(node, elements)
        for node in strategy.node_queue.nodes
        if len(node.stable_composition_sets) == 3
    ]
    return build_diagram(
        request, lines, triples, element_masses, warnings, time.perf_counter() - started
    )


def _conditions(request: CalculationRequest) -> dict:
    from pycalphad import variables as v

    analysis = request.analysis
    step = analysis.composition_step
    conditions = {v.P: analysis.pressure, v.N: 1.0, v.X(analysis.x_element): (0, 1, step)}
    if analysis.kind == "binary":
        axis = analysis.axis
        conditions[v.T] = (axis.start, axis.stop, axis.step)
    else:
        conditions[v.T] = analysis.temperature
        conditions[v.X(analysis.y_element)] = (0, 1, step)
    return conditions


def _equilibrium(point, elements) -> PhaseEquilibrium:
    from pycalphad import variables as v

    from .pycalphad_backend import phase_state

    states = (phase_state(cs, elements) for cs in point.stable_composition_sets)
    return PhaseEquilibrium(
        float(point.global_conditions[v.T]),
        tuple(PhasePoint(state.phase, state.composition) for state in states),
    )
