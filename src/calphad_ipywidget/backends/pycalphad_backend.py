"""pycalphad backend. Only the ``backends/pycalphad_*`` modules import it.

Surface used today (checked against the pycalphad 0.13.0 source):

* public: ``pycalphad.Database`` and its ``elements``, ``species``, ``phases``,
  ``refstates`` and ``references`` attributes;
* ``pycalphad.variables``, ``Workspace``, ``as_property`` and ``mapping.StepStrategy``
  (``iterate``, ``generate_automatic_starting_points``, ``zpf_lines``, the composition
  sets and ``get_property``/``get_local_property`` of the points);
* ``pycalphad.calculate``, for the reference energies of activities;
* internal: ``pycalphad.core.utils.filter_phases`` and ``unpack_species``.

The Scheil analysis lives in ``pycalphad_scheil.py`` and the phase diagrams in
``pycalphad_diagram.py``; material-to-material sections in ``pycalphad_isopleth.py``.
"""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
from io import StringIO
from typing import Any

from ..core.analysis import DIAGRAMS, CalculationRequest
from ..core.catalog import DatabaseSource
from ..core.results import PRESENT, Equilibrium, PhaseState, build_step_result
from ..core.system import ELECTRON, VACANCY, DatabaseInfo, PhaseOption, SpeciesInfo
from .base import AnalysisNotSupported, CalculationError, Progress, Result

_DESCRIPTION_LIMIT = 6000
_MAX_ITERATIONS = 100_000
_PROGRESS_INTERVAL = 0.3  # s
_CHECK_SAMPLES = 20  # equally spaced points, besides the middle of each segment
_CHECK_TOLERANCE = 1.0  # J/mol


@dataclass
class _Handle:
    database: Any
    text: str | None
    cache: dict


class PycalphadBackend:
    supported_analyses: frozenset[str] = frozenset(
        {"one_axis", "scheil", "binary", "ternary", "isopleth"}
    )

    def __init__(self, check_stability: bool = True, properties: bool = True):
        #: ``False`` disables the stability check even when the analysis asks for it.
        self.check_stability = check_stability
        #: Computes thermodynamic properties along the One Axis result.
        self.properties = properties

    def version(self) -> str:
        import pycalphad

        return pycalphad.__version__

    def load(self, source: DatabaseSource) -> _Handle:
        from pycalphad import Database

        if source.obj is not None:
            return _Handle(source.obj, None, {})
        text = source.read()
        database = Database.from_file(StringIO(text), fmt=source.fmt)
        if not database.phases:
            raise ValueError("No phase found: is the content really a database?")
        return _Handle(database, text, {})

    def describe(self, handle: _Handle) -> DatabaseInfo:
        dbf = handle.database
        elements = tuple(sorted(e for e in dbf.elements if e not in (VACANCY, ELECTRON)))
        masses = {el: float(ref.get("mass", 0.0)) for el, ref in dbf.refstates.items()}
        references = getattr(dbf, "references", None) or {}
        return DatabaseInfo(
            elements=elements,
            molar_masses=masses,
            has_vacancy=VACANCY in dbf.elements,
            has_electron=ELECTRON in dbf.elements,
            phase_count=len(dbf.phases),
            species_count=len(dbf.species),
            description=_extract_description(handle.text),
            references=tuple(sorted((str(k), str(v)) for k, v in references.items())),
        )

    def species(self, handle: _Handle, elements: Sequence[str]) -> list[SpeciesInfo]:
        if not elements:
            return []
        found = [
            SpeciesInfo(s.name, {k: float(v) for k, v in s.constituents.items()}, float(s.charge))
            for s in self._active_species(handle.database, elements)
            if s.name != ELECTRON
        ]
        return sorted(found, key=lambda s: s.name)

    def phase_options(self, handle: _Handle, elements: Sequence[str]) -> list[PhaseOption]:
        key = tuple(elements)
        if key not in handle.cache:
            handle.cache[key] = self._phase_options(handle.database, key)
        return handle.cache[key]

    def _phase_options(self, dbf, elements: tuple[str, ...]) -> list[PhaseOption]:
        from pycalphad.core.utils import filter_phases

        if not elements:
            return []
        active = self._active_species(dbf, elements)
        options = []
        for name in sorted(dbf.phases):
            phase = dbf.phases[name]
            # One phase at a time: this way the order/disorder pair hides neither of them.
            problem = None
            try:
                if not filter_phases(dbf, list(active), [name]):
                    continue
            except ValueError as error:
                problem = str(error)
            ordered = phase.model_hints.get("ordered_phase")
            disordered = phase.model_hints.get("disordered_phase")
            is_pair = ordered != disordered
            options.append(
                PhaseOption(
                    name=name,
                    site_ratios=tuple(float(r) for r in phase.sublattices),
                    constituents=tuple(
                        tuple(sorted(s.name for s in sublattice if s in active))
                        for sublattice in phase.constituents
                    ),
                    disordered_partner=disordered if is_pair and ordered == name else None,
                    ordered_partner=ordered if is_pair and disordered == name else None,
                    problem=problem,
                )
            )
        return options

    def resolve_phases(
        self, handle: _Handle, elements: Sequence[str], requested: Sequence[str]
    ) -> list[str]:
        from pycalphad.core.utils import filter_phases

        if not elements or not requested:
            return []
        active = self._active_species(handle.database, elements)
        return filter_phases(handle.database, list(active), list(requested))

    def run(
        self, handle: _Handle, request: CalculationRequest, progress: Progress | None = None
    ) -> Result:
        if request.analysis.kind not in self.supported_analyses:
            raise AnalysisNotSupported(f"Analysis '{request.analysis.kind}' is not supported.")
        if request.analysis.kind == "scheil":
            from .pycalphad_scheil import run_scheil

            return run_scheil(
                handle.database,
                request,
                _mole_fractions(handle.database, request.analysis),
                _element_masses(handle.database, request),
                progress,
            )
        if request.analysis.kind == "isopleth":
            from .pycalphad_isopleth import run_isopleth

            return run_isopleth(handle.database, request, progress)
        if request.analysis.kind in DIAGRAMS:
            from .pycalphad_diagram import run_diagram

            return run_diagram(
                handle.database, request, _element_masses(handle.database, request), progress
            )
        from pycalphad.mapping import StepStrategy

        started = time.perf_counter()
        dbf = handle.database
        strategy = StepStrategy(
            dbf,
            request.system.components,
            list(request.system.phases),
            _step_conditions(dbf, request),
        )
        warnings = []
        # Equivalent to ``do_map()``, step by step, so that progress can be reported.
        strategy.generate_automatic_starting_points()
        reported = started
        for _ in range(_MAX_ITERATIONS):
            if strategy.iterate():
                break
            if progress and time.perf_counter() - reported > _PROGRESS_INTERVAL:
                reported = time.perf_counter()
                progress("mapping", *_coverage(strategy, request))
        else:
            warnings.append("Calculation stopped at the iteration limit; partial result.")

        segments = self._segments(strategy, request, progress)
        if not any(segments):
            raise CalculationError(
                "pycalphad obtained no equilibrium. Check the selected phases, the composition "
                "and the temperature range."
            )
        if self.properties:
            segments = _add_activities(dbf, request, segments)
        if self.check_stability and request.analysis.check_stability:
            warnings += _check_stability(dbf, strategy, request, progress)
        return build_step_result(
            request,
            segments,
            warnings,
            time.perf_counter() - started,
            element_masses=_element_masses(dbf, request),
        )

    def _segments(self, strategy, request: CalculationRequest, progress) -> list[list]:
        elements = request.system.elements
        total = sum(len(line.points) for line in strategy.zpf_lines)
        done, reported = 0, time.perf_counter()
        segments = []
        for line in strategy.zpf_lines:
            segment = []
            for point in line.points:
                segment.append(_equilibrium(point, elements, self.properties))
                done += 1
                if progress and time.perf_counter() - reported > _PROGRESS_INTERVAL:
                    reported = time.perf_counter()
                    progress("properties", done / total, total)
            segments.append(segment)
        return segments

    @staticmethod
    def _active_species(dbf, elements: Sequence[str]):
        from pycalphad.core.utils import unpack_species

        vacancy = [VACANCY] if VACANCY in dbf.elements else []
        return unpack_species(dbf, [*elements, *vacancy])


def _element_masses(dbf, request: CalculationRequest) -> list[float]:
    return [float(dbf.refstates[el]["mass"]) for el in request.system.elements]


def _mole_fractions(dbf, analysis) -> dict:
    """Analysis composition as ``v.X`` conditions."""
    from pycalphad import variables as v

    if analysis.composition_basis == "mass" and analysis.composition:
        # The given composition is that of the whole alloy, so one conversion is enough.
        return v.get_mole_fractions(
            {v.W(el): value for el, value in analysis.composition.items()}, analysis.balance, dbf
        )
    return {v.X(el): value for el, value in analysis.composition.items()}


def _step_conditions(dbf, request: CalculationRequest) -> dict:
    from pycalphad import variables as v

    analysis = request.analysis
    axis = analysis.axis
    return {
        v.T: (axis.start, axis.stop, axis.step),
        v.P: analysis.pressure,
        v.N: analysis.moles,
        **_mole_fractions(dbf, analysis),
    }


def phase_state(composition_set, elements: Sequence[str]) -> PhaseState:
    """Converts a pycalphad composition set, in the order of ``elements``."""
    record = composition_set.phase_record
    names = [str(element) for element in record.nonvacant_elements]
    found = dict(zip(names, (float(x) for x in composition_set.X), strict=True))
    molar_mass = sum(
        found[name] * float(m) for name, m in zip(names, record.molar_masses, strict=True)
    )
    fractions = tuple(found.get(element, 0.0) for element in elements)
    return PhaseState(str(record.phase_name), float(composition_set.NP), fractions, molar_mass)


def _equilibrium(point, elements: Sequence[str], properties: bool) -> Equilibrium:
    from pycalphad import variables as v

    states = tuple(phase_state(cs, elements) for cs in point.stable_composition_sets)
    temperature = float(point.global_conditions[v.T])
    if not properties:
        return Equilibrium(temperature, states)
    states = tuple(
        replace(state, properties=_properties(point, state.phase, cs))
        for state, cs in zip(states, point.stable_composition_sets, strict=True)
    )
    system = _properties(point)
    if any(cs.NP < PRESENT for cs in point.stable_composition_sets):
        # At the exact temperature where a phase appears or vanishes the heat capacity jumps;
        # pycalphad returns neither of the two sides there.
        system["CP"] = float("nan")
    for element in elements:
        # With a single element pycalphad cannot index the potential, which is just G.
        system[f"MU({element})"] = (
            system["G"] if len(elements) == 1 else _property(point.get_property, f"MU({element})")
        )
    return Equilibrium(temperature, states, system)


def _properties(point, phase: str | None = None, composition_set=None) -> dict:
    """G, H, S and CP of the system or, given a composition set, of that phase.

    The system heat capacity is the derivative of the equilibrium enthalpy, so it includes the
    heat of the phase changes in progress; that of a phase is at fixed constitution.
    """
    if composition_set is None:
        names = {"G": "GM", "H": "HM", "S": "SM", "CP": "HM.T"}
        return {key: _property(point.get_property, name) for key, name in names.items()}

    def local(prop):
        return point.get_local_property(composition_set, prop)

    names = {"G": "GM", "H": "HM", "S": "SM", "CP": "CPM"}
    return {key: _property(local, f"{name}({phase})") for key, name in names.items()}


def _property(get, name: str) -> float:
    """``nan`` when pycalphad cannot compute the property at a point."""
    import numpy
    from pycalphad import as_property

    try:
        return float(numpy.squeeze(get(as_property(name))))
    except (ArithmeticError, ValueError, TypeError, numpy.linalg.LinAlgError):
        return float("nan")


def _add_activities(dbf, request: CalculationRequest, segments: list[list]) -> list[list]:
    """Activities relative to the pure element, at the same temperature and pressure, in the
    structure the database gives as its reference. Elements whose reference is not a phase
    of the database (such as a gas molecule) are left out."""
    import numpy
    from pycalphad import calculate
    from pycalphad import variables as v

    temperatures = numpy.unique([e.temperature for segment in segments for e in segment])
    references = {}
    for element in request.system.elements:
        phase = str(dbf.refstates.get(element, {}).get("phase", "")).upper()
        if phase not in dbf.phases:
            continue
        components = [element, *([VACANCY] if VACANCY in dbf.elements else [])]
        try:
            energies = calculate(
                dbf,
                components,
                phase,
                T=temperatures,
                P=request.analysis.pressure,
                output="GM",
            ).GM.values.reshape(len(temperatures), -1)
        except (ArithmeticError, ValueError, KeyError):
            continue
        references[element] = numpy.nanmin(energies, axis=1)

    def with_activities(equilibrium: Equilibrium) -> Equilibrium:
        index = int(numpy.searchsorted(temperatures, equilibrium.temperature))
        found = dict(equilibrium.properties)
        for element, energies in references.items():
            exponent = (found[f"MU({element})"] - energies[index]) / (
                float(v.R) * equilibrium.temperature
            )
            found[f"AC({element})"] = float(numpy.exp(exponent))
        return replace(equilibrium, properties=found)

    return [[with_activities(e) for e in segment] for segment in segments]


def _coverage(strategy, request: CalculationRequest) -> tuple[float, int]:
    from pycalphad import variables as v

    spans, count = [], 0
    for line in strategy.zpf_lines:
        temperatures = [float(point.global_conditions[v.T]) for point in line.points]
        if temperatures:
            spans.append((min(temperatures), max(temperatures)))
            count += len(temperatures)
    covered, reached = 0.0, float("-inf")
    for low, high in sorted(spans):
        covered += max(0.0, high - max(low, reached))
        reached = max(reached, high)
    width = request.analysis.axis.stop - request.analysis.axis.start
    return min(covered / width, 1.0), count


def _check_stability(dbf, strategy, request: CalculationRequest, progress) -> list[str]:
    """Looks for stretches where the mapping followed a metastable equilibrium.

    ``StepStrategy`` tracks the phase sets from one point to the next and may fail to
    notice a phase that became stable. Here some points are recomputed independently: a
    lower Gibbs energy indicates the problem.
    """
    from pycalphad import Workspace, as_property
    from pycalphad import variables as v

    lines = [line.points for line in strategy.zpf_lines if line.points]
    points = sorted((p for line in lines for p in line), key=lambda p: p.global_conditions[v.T])
    chosen = {id(line[len(line) // 2]) for line in lines}
    stride = max(1, len(points) // _CHECK_SAMPLES)
    chosen |= {id(p) for p in points[stride // 2 :: stride]}
    sample = [p for p in points if id(p) in chosen]

    conditions = _step_conditions(dbf, request)
    suspects, reported = [], time.perf_counter()
    for index, point in enumerate(sample):
        temperature = float(point.global_conditions[v.T])
        reference = Workspace(
            dbf,
            request.system.components,
            list(request.system.phases),
            {**conditions, v.T: temperature},
        )
        excess = float(point.get_property(as_property("GM")).item()) - float(
            reference.get("GM").item()
        )
        if excess > _CHECK_TOLERANCE:
            names = sorted(cs.phase_record.phase_name for cs in reference.get_composition_sets())
            suspects.append((temperature, excess, " + ".join(names)))
        if progress and time.perf_counter() - reported > _PROGRESS_INTERVAL:
            reported = time.perf_counter()
            progress("checking", (index + 1) / len(sample), len(points))
    return [
        f"Possible metastable equilibrium at {t - 273.15:.0f} °C ({t:.0f} K): computing this "
        f"point on its own found an energy {excess:.1f} J/mol lower, with {phases}. "
        "Check this region before using the result."
        for t, excess, phases in suspects
    ]


def _extract_description(text: str | None) -> str:
    """pycalphad ignores ``DATABASE_INFO`` and comments; we read them from the source text."""
    if not text:
        return ""
    info = re.search(
        r"^[ \t]*DATABASE_INFO\b(.*?)!", text, re.DOTALL | re.MULTILINE | re.IGNORECASE
    )
    if info:
        return info.group(1).strip()[:_DESCRIPTION_LIMIT]
    comments = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("$"):
            comments.append(line.lstrip("$").rstrip())
        elif line:
            break
    return "\n".join(comments).strip()[:_DESCRIPTION_LIMIT]
