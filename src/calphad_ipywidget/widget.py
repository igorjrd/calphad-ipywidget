"""The ipywidget: a thin shell between the ``Controller`` and the frontend.

Protocol: the frontend sends ``{"command": ..., "payload": ...}`` as a custom message;
the kernel answers by updating the ``state`` trait.
"""

from __future__ import annotations

import threading
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import anywidget
import traitlets

from .backends.base import CalphadBackend, Result
from .backends.pycalphad_backend import PycalphadBackend
from .controller import Controller
from .core.analysis import CalculationRequest
from .core.catalog import DatabaseCatalog
from .core.system import SystemDefinition

_STATIC = Path(__file__).parent / "static"


class CalphadWidget(anywidget.AnyWidget):
    """pycalphad system and analysis definition in a notebook.

    Parameters
    ----------
    databases :
        Path or URL of a database (``.tdb``/``.dat``); path, URL, text or ``dict`` of a
        JSON catalog; a ``pycalphad.Database``; or a list of those.
    database : str, optional
        Name of the catalog database to open (default: the first one).
    elements : iterable of str, optional
        Preselected elements.
    backend : CalphadBackend, optional
        Replaces the pycalphad adapter.
    background : bool, optional
        Whether the Calculate button computes in a thread, so that it can be cancelled
        (default). ``run`` always computes in the calling cell. Google Colab requires
        ``False``.
    """

    _esm = _STATIC / "widget.js"
    _css = _STATIC / "widget.css"

    state = traitlets.Dict().tag(sync=True)
    #: Last result; kept apart from ``state`` so that it is only sent when it changes.
    result_data = traitlets.Dict().tag(sync=True)
    #: Values of the free plot of a One Axis result.
    plot_data = traitlets.Dict().tag(sync=True)
    #: Progress of the running calculation (empty when there is none).
    progress = traitlets.Dict().tag(sync=True)
    #: Counts processed messages, so the frontend knows an answer has arrived.
    revision = traitlets.Int(0).tag(sync=True)

    def __init__(
        self,
        databases: Any = None,
        *,
        database: str | None = None,
        elements: Iterable[str] | None = None,
        backend: CalphadBackend | None = None,
        background: bool = True,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._shown_result = 0
        self._shown_plot: tuple = ()
        # A background calculation refreshes the widget from its own thread.
        self._refreshing = threading.RLock()
        # Catalog errors are notebook errors: they propagate.
        self._controller = Controller(
            backend or PycalphadBackend(), DatabaseCatalog.from_any(databases), background
        )
        self._controller.on_progress = self._report_progress
        self._controller.on_finished = self._refresh
        if database is None:
            database = next(iter(self._controller.sources), None)
        else:
            database = self._controller.find_database(database)
        if database is not None:
            # Download/read failures show on screen, so the user can pick another one.
            self._controller.dispatch("select_database", {"id": database})
        if elements is not None and self._controller.current is not None:
            self._controller.set_elements(elements)
        self._refresh()
        self.on_msg(self._on_message)

    def _refresh(self) -> None:
        with self._refreshing:
            if not self._controller.running:
                self.progress = {}
            if self._controller.result_id != self._shown_result:
                self._shown_result = self._controller.result_id
                self.result_data = self._controller.result.to_dict()
            plot = (self._shown_result, self._controller.plot_x, self._controller.plot_y)
            if plot != self._shown_plot:
                self._shown_plot = plot
                self.plot_data = self._controller.plot_data()
            self.state = self._controller.view()

    def _report_progress(self, stage: str, fraction: float, points: int) -> None:
        self.progress = {"stage": stage, "fraction": fraction, "points": points}

    def _on_message(self, _widget, content, _buffers) -> None:
        if not isinstance(content, dict) or "command" not in content:
            return
        try:
            self._controller.dispatch(content["command"], content.get("payload"))
            self._refresh()
        finally:
            self.revision += 1

    def _apply(self, action, *args, **kwargs) -> CalphadWidget:
        self._controller.error = None
        try:
            action(*args, **kwargs)
        finally:
            self._refresh()
        return self

    # ------------------------------------------------------------ Python API

    def add_database(self, spec: Any, *, select: bool = True) -> CalphadWidget:
        return self._apply(self._controller.add_databases, spec, select=select)

    def select_database(self, name: str) -> CalphadWidget:
        return self._apply(self._controller.select_database, name)

    def select_elements(self, *elements: str) -> CalphadWidget:
        return self._apply(self._controller.set_elements, elements)

    def include_phases(self, *names: str) -> CalphadWidget:
        return self._apply(self._controller.set_phases, names, True)

    def exclude_phases(self, *names: str) -> CalphadWidget:
        return self._apply(self._controller.set_phases, names, False)

    def set_one_axis(self, **fields) -> CalphadWidget:
        """Selects the One Axis analysis and changes fields,
        e.g. ``set_one_axis(composition={"CR": 18})``. ``check_stability=True`` recomputes
        sample points to detect metastable equilibria (off by default, much slower)."""
        return self._apply(self._controller.update_analysis, {"kind": "one_axis", **fields})

    def set_scheil(self, **fields) -> CalphadWidget:
        """Selects the Scheil analysis and changes fields: composition (as in
        ``set_one_axis``), ``step`` (K), ``stop_liquid`` (%), ``liquid_phase`` and
        ``compare_equilibrium``."""
        if "step" in fields:
            fields["scheil_step"] = fields.pop("step")
        return self._apply(self._controller.update_analysis, {"kind": "scheil", **fields})

    def set_binary(self, **fields) -> CalphadWidget:
        """Selects the binary phase diagram and changes fields: ``x_element``,
        ``temperature_unit``, ``start``, ``stop``, ``step`` (temperature),
        ``composition_step`` (mol %) and ``pressure``."""
        return self._apply(self._controller.update_analysis, {"kind": "binary", **fields})

    def set_ternary(self, **fields) -> CalphadWidget:
        """Selects the ternary isothermal section and changes fields: ``temperature`` (in
        ``temperature_unit``), ``x_element``, ``y_element``, ``composition_step`` (mol %)
        and ``pressure``."""
        if "temperature" in fields:
            fields["isotherm"] = fields.pop("temperature")
        return self._apply(self._controller.update_analysis, {"kind": "ternary", **fields})

    def set_isopleth(self, **fields) -> CalphadWidget:
        """Selects the material-to-material analysis (isopleth) and changes fields:
        ``material_a`` and ``material_b`` (dicts of amounts in ``composition_unit``),
        ``balance_a``, ``balance_b``, ``temperature_unit``, ``start``, ``stop``, ``step``
        (temperature), ``composition_step`` (% of material B) and ``pressure``."""
        return self._apply(self._controller.update_analysis, {"kind": "isopleth", **fields})

    def set_plot(self, x: str | None = None, y: str | Iterable[str] | None = None) -> CalphadWidget:
        """Axes of the "Custom plot" view of a One Axis result, e.g.
        ``set_plot(x="T", y=["H", "CP"])``. ``result.values`` documents the expressions."""
        return self._apply(self._controller.set_plot, x, y)

    @property
    def system(self) -> SystemDefinition:
        """Current system; raises ``ValidationError`` if incomplete."""
        return self._controller.system()

    def calculation_request(self) -> CalculationRequest:
        """Validated system and analysis, ready for a backend."""
        return self._controller.calculation_request()

    def run(self) -> Result:
        """Runs the analysis and returns the result (also shown in the widget)."""
        self._apply(self._controller.run)
        return self._controller.result

    @property
    def result(self) -> Result | None:
        """Last computed result."""
        return self._controller.result

    def cancel(self) -> CalphadWidget:
        """Cancels the calculation started with the Calculate button."""
        self._controller.cancel()
        return self

    def wait(self, timeout: float | None = None) -> bool:
        """Waits for the calculation started with the Calculate button; ``False`` on timeout."""
        job = self._controller.job
        return job is None or job.wait(timeout)

    def plot(self, **kwargs):
        """Matplotlib plot of the last result; see ``StepResult.plot``.

        One Axis: ``plot()`` shows the phase amounts and ``plot(y=["H"])``, optionally with
        ``x``, any variables or expressions. Scheil: the phases formed along
        solidification, or ``plot(view="phases")``. ``plot(phase="FCC_A1")``: composition.
        """
        if self.result is None:
            raise ValueError(
                "No result yet: use the Calculate button (Analysis tab) or widget.run()."
            )
        # Material to material keeps the basis in which the materials were given.
        if self.result.request.analysis.kind != "isopleth":
            kwargs.setdefault("amount", self._controller.draft.phase_amount)
        kwargs.setdefault("temperature_unit", self._controller.draft.temperature_unit)
        return self.result.plot(**kwargs)
