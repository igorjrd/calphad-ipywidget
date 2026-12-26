"""Material-to-material sections: part of the pycalphad backend.

Each material is a ``pycalphad.variables.Component`` (a fixed combination of elements) and the
section is mapped with ``pycalphad.mapping.IsoplethStrategy``. Surface used:
``generate_automatic_starting_points``, ``iterate``, ``zpf_lines``, ``get_zpf_data`` and
``get_invariant_data``.
"""

from __future__ import annotations

import time

from ..core.analysis import CalculationRequest
from ..core.isopleth import IsoplethResult, build_isopleth
from .base import CalculationError, Progress

_MAX_ITERATIONS = 200_000
_PROGRESS_INTERVAL = 0.3  # s
# The axis stops just short of pure B: at 1 - 1e-16, the limit pycalphad would use, the solver
# fails when two or more components of the basis are absent (pycalphad 0.13.0).
_LAST = 1 - 1e-9
_A, _B = "MATERIAL_A", "MATERIAL_B"


def run_isopleth(
    dbf, request: CalculationRequest, progress: Progress | None = None
) -> IsoplethResult:
    from pycalphad import variables as v
    from pycalphad.mapping import IsoplethStrategy

    started = time.perf_counter()
    report = progress or (lambda *_: None)
    report("starting_points", -1.0, 0)

    analysis = request.analysis
    masses = {el: float(dbf.refstates[el]["mass"]) for el in request.system.elements}
    materials = [analysis.material_a, analysis.material_b]
    # One unit of a material is 100 g (mass basis) or 1 mol of atoms (mole basis), so that the
    # fraction of component B is the mass or mole fraction of material B.
    if analysis.composition_basis == "mass":
        amounts = [{el: 100 * w / masses[el] for el, w in m.items()} for m in materials]
    else:
        amounts = materials
    a, b = (v.Component(name, dict(m)) for name, m in zip((_A, _B), amounts, strict=True))
    # The other components of the basis: elements, held at zero.
    others = _complete_basis(amounts, request.system.elements)
    components = [a, b, *others]
    if request.system.include_vacancy:
        components.append("VA")
    axis = analysis.axis
    conditions = {
        v.P: analysis.pressure,
        v.N: 1.0,
        v.T: (axis.start, axis.stop, axis.step),
        v.X(b): (0, _LAST, analysis.composition_step),
        **{v.X(el): 0 for el in others},
    }

    strategy = IsoplethStrategy(dbf, components, list(request.system.phases), conditions)
    strategy.generate_automatic_starting_points()
    warnings: list[str] = []
    reported = 0.0
    for _ in range(_MAX_ITERATIONS):
        if strategy.iterate():
            break
        if time.perf_counter() - reported > _PROGRESS_INTERVAL:
            reported = time.perf_counter()
            report("diagram", -1.0, sum(len(line.points) for line in strategy.zpf_lines))
    else:
        warnings.append("Calculation stopped at the iteration limit; partial result.")

    if not strategy.zpf_lines:
        raise CalculationError(
            "pycalphad found no phase boundary. Check the selected phases and the temperature "
            "range."
        )
    lines = [
        (str(line.fixed_phases[0]), [str(p) for p in line.free_phases], data.x, data.y)
        for line, data in zip(
            strategy.zpf_lines, strategy.get_zpf_data(v.X(b), v.T).data, strict=True
        )
    ]
    invariants = [
        (found.x, found.y, {str(name) for names in found.data for name in _names(names)})
        for found in _invariant_data(strategy, v.X(b), v.T)
    ]
    # Mean molar mass of the atoms of each material, to convert the axis between bases.
    molar = tuple(sum(n * masses[el] for el, n in m.items()) / sum(m.values()) for m in amounts)
    return build_isopleth(
        request, lines, invariants, molar, warnings, time.perf_counter() - started
    )


def _invariant_data(strategy, x, y) -> list:
    """``get_invariant_data``, one node at a time.

    pycalphad 0.13.0 raises for the whole map when an invariant node has no segment inside the
    section (seen when a material lacks several elements). Such a node has nothing to draw.
    """
    nodes = strategy.node_queue.nodes
    found = []
    try:
        for node in list(nodes):
            strategy.node_queue.nodes = [node]
            try:
                found += strategy.get_invariant_data(x, y)
            except ValueError as error:
                if "at least one array" not in str(error):
                    raise
    finally:
        strategy.node_queue.nodes = nodes
    return found


def _names(data):
    """Phase names of one point of an invariant, as pycalphad returns them."""
    if isinstance(data, str):
        return [data]
    phase = getattr(data, "phase", None)
    return _names(phase) if phase is not None else [n for item in data for n in _names(item)]


def _complete_basis(materials: list, elements) -> list[str]:
    """Elements that, with the two materials, span the composition space of ``elements``."""
    import numpy

    rows = [[m.get(el, 0.0) for el in elements] for m in materials]
    chosen = []
    for index, element in enumerate(elements):
        if len(rows) == len(elements):
            break
        candidate = rows + [[float(i == index) for i in range(len(elements))]]
        if numpy.linalg.matrix_rank(numpy.array(candidate)) == len(candidate):
            rows = candidate
            chosen.append(element)
    return chosen
