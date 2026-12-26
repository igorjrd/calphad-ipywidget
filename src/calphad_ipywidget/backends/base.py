"""Contract between the widget and the calculation library.

Controller and interface only know this contract and the types in ``core``. Changes in
the pycalphad API should be confined to the backend implementation.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Protocol

from ..core.analysis import CalculationRequest
from ..core.catalog import DatabaseSource
from ..core.diagram import DiagramResult
from ..core.isopleth import IsoplethResult
from ..core.results import StepResult
from ..core.solidification import ScheilResult
from ..core.system import DatabaseInfo, PhaseOption, SpeciesInfo

Result = StepResult | ScheilResult | DiagramResult | IsoplethResult


class AnalysisNotSupported(NotImplementedError):
    pass


class CalculationError(RuntimeError):
    """The calculation finished without producing a result."""


#: Receives the stage (``"starting_points"``, ``"diagram"``, ``"mapping"``, ``"checking"``,
#: ``"liquidus"``, ``"scheil"``, ``"equilibrium"`` or ``"properties"``), the completed fraction (0 to 1;
#: negative if unknown)
#: and the number of computed points. It may raise ``CalculationCancelled``: backends call
#: it between steps and must let that exception through.
Progress = Callable[[str, float, int], None]


class CalphadBackend(Protocol):
    #: Analysis kinds (``analysis.kind``) that ``run`` knows how to execute.
    supported_analyses: frozenset[str]

    def version(self) -> str: ...

    def load(self, source: DatabaseSource) -> Any:
        """Returns an opaque database *handle*."""

    def describe(self, handle: Any) -> DatabaseInfo: ...

    def species(self, handle: Any, elements: Sequence[str]) -> list[SpeciesInfo]: ...

    def phase_options(self, handle: Any, elements: Sequence[str]) -> list[PhaseOption]: ...

    def resolve_phases(
        self, handle: Any, elements: Sequence[str], requested: Sequence[str]
    ) -> list[str]:
        """Phases that actually enter the calculation, given what the user checked."""

    def run(
        self, handle: Any, request: CalculationRequest, progress: Progress | None = None
    ) -> Result: ...
