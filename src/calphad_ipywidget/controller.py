"""Session state and commands. Does not depend on Jupyter nor import pycalphad."""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, replace
from typing import Any

from .backends.base import CalphadBackend, Progress, Result
from .core.analysis import AnalysisDraft, CalculationRequest, default_axes, default_liquid
from .core.catalog import DatabaseCatalog, DatabaseSource, guess_format, is_url
from .core.results import StepResult
from .core.system import VACANCY, Issue, SystemDefinition, ValidationError
from .core.variables import parse
from .jobs import Job

MAX_CURVES = 24


class Controller:
    #: Commands the interface can send.
    COMMANDS = frozenset(
        {
            "select_database",
            "add_url",
            "add_file",
            "remove_database",
            "toggle_element",
            "set_elements",
            "set_phases",
            "update_analysis",
            "set_plot",
            "run",
            "cancel",
        }
    )

    def __init__(
        self,
        backend: CalphadBackend,
        catalog: DatabaseCatalog | None = None,
        background: bool = False,
    ):
        self.backend = backend
        #: Whether the interface's ``run`` command computes in a thread (cancellable).
        self.background = background
        self.job: Job | None = None
        #: Called from the worker thread when a background calculation ends.
        self.on_finished: Callable[[], None] | None = None
        self._ids = itertools.count(1)
        self.sources: dict[str, DatabaseSource] = {}
        self._handles: dict[str, Any] = {}
        self.current: str | None = None
        self.info = None
        self.elements: list[str] = []
        self.excluded: set[str] = set()
        self.draft = AnalysisDraft()
        #: Axes of the free plot of a One Axis result: expressions of ``core.variables``.
        self.plot_x = "T"
        self.plot_y: tuple[str, ...] = ("H",)
        self.error: str | None = None
        self.notice: str | None = None
        self.result: Result | None = None
        #: Changes with every new result.
        self.result_id = 0
        #: Called during ``run`` with the completed fraction and the number of points.
        self.on_progress: Progress | None = None
        for source in catalog or ():
            self._register(source)

    # ------------------------------------------------------------------ databases

    def _register(self, source: DatabaseSource) -> str:
        key = f"db{next(self._ids)}"
        self.sources[key] = source
        return key

    def add_databases(self, spec: Any, select: bool = True) -> list[str]:
        sources = DatabaseCatalog.from_any(spec).sources
        if not sources:
            raise ValueError("No database found.")
        keys = [self._register(source) for source in sources]
        if select:
            try:
                self.select_database(keys[0])
            except Exception:
                if len(keys) == 1:  # do not keep in the menu a database that cannot be opened
                    del self.sources[keys[0]]
                raise
        return keys

    def find_database(self, name_or_id: str) -> str:
        if name_or_id in self.sources:
            return name_or_id
        for key, source in self.sources.items():
            if source.name == name_or_id:
                return key
        names = ", ".join(s.name for s in self.sources.values()) or "none"
        raise ValueError(f"Database {name_or_id!r} not found. Available: {names}.")

    def select_database(self, id: str) -> None:
        key = self.find_database(id)
        if key not in self._handles:
            source = self.sources[key]
            try:
                self._handles[key] = self.backend.load(source)
            except Exception as error:
                reason = f"{type(error).__name__}: {error}"
                raise ValueError(f"Could not open {source.name!r}. {reason}") from error
        info = self.backend.describe(self._handles[key])
        if key != self.current:
            self.excluded.clear()
        self.current, self.info = key, info
        self._apply_elements([e for e in self.elements if e in info.elements])

    def add_url(self, url: str, name: str = "") -> None:
        url = url.strip()
        if not is_url(url):
            raise ValueError("Enter a URL starting with http:// or https://.")
        sources = DatabaseCatalog.from_any(url).sources
        if name and len(sources) == 1:
            sources = [replace(sources[0], name=name)]
        self.add_databases(sources)

    def add_file(self, filename: str, content: str) -> None:
        if filename.lower().endswith(".json"):
            # No access to the source folder: only absolute links make sense.
            sources = DatabaseCatalog.from_json(content).sources
            if any(s.location and not is_url(s.location) for s in sources):
                raise ValueError(
                    "A catalog uploaded through the interface can only use http(s) URLs."
                )
        else:
            sources = [DatabaseSource(filename, content=content, fmt=guess_format(filename))]
        self.add_databases(sources)

    def remove_database(self, id: str) -> None:
        key = self.find_database(id)
        del self.sources[key]
        self._handles.pop(key, None)
        if key == self.current:
            self.current, self.info = None, None
            self.excluded.clear()
            self._apply_elements([])

    # --------------------------------------------------------------------- system

    def _handle(self):
        if self.current is None:
            raise ValueError("Select a database first.")
        return self._handles[self.current]

    def _apply_elements(self, elements: Iterable[str]) -> None:
        self.elements = sorted(set(elements))
        self.draft.sync_elements(self.elements)

    def set_elements(self, elements: Iterable[str]) -> None:
        self._handle()
        wanted = {e.strip().upper() for e in elements} - {VACANCY}  # vacancy is automatic
        unknown = sorted(wanted - set(self.info.elements))
        if unknown:
            raise ValueError(f"Elements missing from the database: {', '.join(unknown)}.")
        self._apply_elements(wanted)

    def toggle_element(self, element: str) -> None:
        self.set_elements(set(self.elements) ^ {element.upper()})

    def phase_options(self):
        if self.current is None:
            return []
        return self.backend.phase_options(self._handle(), self.elements)

    def set_phases(self, names: Iterable[str], included: bool) -> None:
        self._handle()
        names = {n.upper() for n in names}
        unknown = sorted(names - {o.name for o in self.phase_options()})
        if unknown:
            raise ValueError(f"Phases not available in this system: {', '.join(unknown)}.")
        if included:
            self.excluded -= names
        else:
            self.excluded |= names

    def selected_phases(self) -> list[str]:
        """Effective phases: the checked ones, after the backend rules."""
        requested = [
            o.name for o in self.phase_options() if o.name not in self.excluded and not o.problem
        ]
        if not requested:
            return []
        return self.backend.resolve_phases(self._handle(), self.elements, requested)

    def system(self) -> SystemDefinition:
        if self.current is None:
            raise ValidationError([Issue("database", "Select a database.")])
        if not self.elements:
            raise ValidationError([Issue("elements", "Select at least one element.")])
        phases = self.selected_phases()
        if not phases:
            raise ValidationError([Issue("phases", "Select at least one phase.")])
        return SystemDefinition(
            database=self.sources[self.current].name,
            elements=tuple(self.elements),
            phases=tuple(phases),
            include_vacancy=self.info.has_vacancy,
        )

    # ------------------------------------------------------------------- analysis

    def update_analysis(self, patch: Mapping) -> None:
        for name in ("balance", "balance_a", "balance_b"):
            if name in patch and str(patch[name]).upper() not in self.elements:
                raise ValueError(f"The balance must be an element of the system: {patch[name]!r}.")
        masses = self.info.molar_masses if self.info else {}
        self.draft.update(patch, masses)
        self.draft.sync_elements(self.elements)

    def set_plot(self, x: str | None = None, y: str | Iterable[str] | None = None) -> None:
        """Chooses what the free plot shows. ``y`` is a list of expressions or one string
        with them separated by ``;``."""
        if x is not None:
            self.plot_x = str(x).strip() or "T"
        if y is not None:
            items = y.split(";") if isinstance(y, str) else y
            wanted = tuple(dict.fromkeys(str(item).strip() for item in items if str(item).strip()))
            if len(wanted) > MAX_CURVES:
                raise ValueError(f"At most {MAX_CURVES} curves in a plot.")
            self.plot_y = wanted

    def plot_data(self) -> dict:
        """Values of the free plot. Each expression fails on its own, with its message."""
        result = self.result
        if not isinstance(result, StepResult):
            return {}
        errors: list[str] = []

        def curve(text: str) -> dict | None:
            try:
                parsed = parse(text)
                return {
                    "name": parsed.text,
                    "label": parsed.description,
                    "unit": parsed.unit,
                    "values": result.values(text),
                }
            except ValueError as error:
                errors.append(str(error))
                return None

        x = curve(self.plot_x)
        series = [found for found in map(curve, self.plot_y) if found]
        return {"x": x, "series": series, "errors": errors, "variables": result.variables()}

    def calculation_request(self) -> CalculationRequest:
        system = self.system()
        analysis, issues = self.draft.build(self.elements, system.phases)
        if issues:
            raise ValidationError(issues)
        return CalculationRequest(system, analysis)

    @property
    def running(self) -> bool:
        return self.job is not None and self.job.running

    def _prepare(self) -> tuple[Any, CalculationRequest, str]:
        """Snapshot of what a calculation needs; later edits do not affect it."""
        if self.running:
            raise ValueError("A calculation is already running.")
        request = self.calculation_request()
        return self._handle(), request, self.current

    def _publish(self, result: Result, source: str) -> None:
        self.result = result
        self.result_id += 1
        self._result_source = source

    def run(self) -> Result:
        """Computes in the calling thread."""
        handle, request, source = self._prepare()
        result = self.backend.run(handle, request, self.on_progress)
        self._publish(result, source)
        return result

    def start(self) -> Job:
        """Computes in a worker thread; ``cancel`` stops it."""
        handle, request, source = self._prepare()

        def work(job: Job):
            def progress(stage: str, fraction: float, points: int) -> None:
                job.check()
                if self.on_progress:
                    with job.shielded():
                        self.on_progress(stage, fraction, points)

            return self.backend.run(handle, request, progress)

        def done(job: Job, result, error) -> None:
            if error is not None:
                self.error = f"{type(error).__name__}: {error}"
            elif job.cancelled:
                self.notice = "Calculation cancelled."
            else:
                self._publish(result, source)
            self.job = None
            if self.on_finished:
                self.on_finished()

        self.notice = None
        self.job = Job(work, done)
        return self.job.start()

    def cancel(self) -> None:
        job = self.job
        if job is not None:
            job.cancel()

    def result_is_stale(self, request: CalculationRequest | None) -> bool:
        """Have the system or the analysis changed since the last calculation?"""
        if self.result is None:
            return False
        if request is None or self._result_source != self.current:
            return True
        # The phase amount basis only changes the display: the result holds both.
        old = self.result.request
        analysis = replace(request.analysis, phase_amount=old.analysis.phase_amount)
        return CalculationRequest(request.system, analysis) != old

    # ------------------------------------------------------------------ interface

    def dispatch(self, command: str, payload: Mapping | None = None) -> None:
        """Runs a command coming from the interface; errors become on-screen messages."""
        self.error = None
        try:
            if command not in self.COMMANDS:
                raise ValueError(f"Unknown command: {command}")
            payload = dict(payload or {})
            if command != "cancel":
                self.notice = None
            if command == "update_analysis":
                self.update_analysis(payload)
            elif command == "run" and self.background:
                self.start()
            else:
                getattr(self, command)(**payload)
        except Exception as error:  # noqa: BLE001 - bad input must not break the interface
            self.error = f"{type(error).__name__}: {error}"

    def view(self) -> dict:
        """Serializable snapshot of everything the interface needs to draw."""
        selected = set(self.selected_phases())
        analysis, analysis_issues = self.draft.build(self.elements, sorted(selected))
        system, system_issues = None, []
        try:
            system = self.system()
        except ValidationError as error:
            system_issues = error.issues

        database, species = None, []
        if self.current is not None:
            database = {**asdict(self.info), "origin": self.sources[self.current].origin}
            species = [asdict(s) for s in self.backend.species(self._handle(), self.elements)]

        phases = [
            {
                **asdict(option),
                "included": option.name not in self.excluded and not option.problem,
                # checked, but absorbed by the model of the ordered phase
                "covered": option.name not in self.excluded
                and option.name not in selected
                and option.ordered_partner in selected,
            }
            for option in self.phase_options()
        ]

        request = None
        if system and analysis:
            request = CalculationRequest(system, analysis)

        return {
            "databases": [
                {"id": key, "name": s.name, "description": s.description}
                for key, s in self.sources.items()
            ],
            "current": self.current,
            "database": database,
            "elements": self.elements,
            "phases": phases,
            "selected_phases": sorted(selected),
            "species": species,
            "analysis": self.draft.to_dict(),
            "plot": {"x": self.plot_x, "y": list(self.plot_y)},
            "balance_value": self.draft.balance_value(),
            "material_balance": {s: self.draft.material_balance(s) for s in ("a", "b")},
            "liquid_phase": default_liquid(sorted(selected), self.draft.liquid_phase),
            "axis_elements": default_axes(
                self.elements, self.draft.x_element, self.draft.y_element
            ),
            "system_issues": [i.to_dict() for i in system_issues],
            "analysis_issues": [i.to_dict() for i in analysis_issues],
            "request": request.to_dict() if request else None,
            "can_run": bool(request) and request.analysis.kind in self.backend.supported_analyses,
            "result_stale": self.result_is_stale(request),
            "backend_version": self.backend.version(),
            "error": self.error,
            "notice": self.notice,
            "running": self.running,
            "cancelling": self.running and self.job.cancelled,
        }
