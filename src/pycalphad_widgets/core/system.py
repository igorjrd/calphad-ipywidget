"""Description of a database and definition of a system."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass

#: Pseudo-elements the user does not pick directly.
VACANCY = "VA"
ELECTRON = "/-"


@dataclass(frozen=True)
class SpeciesInfo:
    name: str
    constituents: dict[str, float]
    charge: float = 0.0


@dataclass(frozen=True)
class DatabaseInfo:
    elements: tuple[str, ...]  # without VA and /-
    molar_masses: dict[str, float]
    has_vacancy: bool
    has_electron: bool
    phase_count: int
    species_count: int
    description: str = ""
    references: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class PhaseOption:
    """A phase that can be part of the system formed by the chosen elements."""

    name: str
    site_ratios: tuple[float, ...]
    constituents: tuple[tuple[str, ...], ...]  # only the active ones, per sublattice
    disordered_partner: str | None = None  # set on the ordered phase
    ordered_partner: str | None = None  # set on the disordered phase
    problem: str | None = None  # reason why it cannot be selected


@dataclass(frozen=True)
class SystemDefinition:
    database: str
    elements: tuple[str, ...]
    phases: tuple[str, ...]
    include_vacancy: bool = True

    @property
    def components(self) -> list[str]:
        return [*self.elements, *([VACANCY] if self.include_vacancy else [])]

    def to_dict(self) -> dict:
        return {
            "database": self.database,
            "elements": list(self.elements),
            "components": self.components,
            "phases": list(self.phases),
        }


@dataclass(frozen=True)
class Issue:
    field: str
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


class ValidationError(ValueError):
    """Incomplete system or analysis; ``issues`` tells what is missing."""

    def __init__(self, issues: Sequence[Issue]):
        self.issues = list(issues)
        super().__init__("; ".join(issue.message for issue in self.issues))
