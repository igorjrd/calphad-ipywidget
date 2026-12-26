"""Analysis definitions, independent of the pycalphad API.

There are two representations:

* the *draft* (``AnalysisDraft``): what is typed in the form, possibly incomplete or
  invalid;
* the *specification* (``OneAxisAnalysis`` or ``ScheilAnalysis``): validated, in fixed
  units (K, Pa, mol, fractions from 0 to 1), which is the contract handed to the backend.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, fields

from .system import Issue, SystemDefinition

#: unit -> (basis, value that corresponds to 100 %)
COMPOSITION_UNITS = {
    "mole_fraction": ("mole", 1.0),
    "mole_percent": ("mole", 100.0),
    "mass_fraction": ("mass", 1.0),
    "mass_percent": ("mass", 100.0),
}
TEMPERATURE_UNITS = {"K": 0.0, "C": 273.15}  # offset to Kelvin
PHASE_AMOUNTS = ("mole", "mass")
KINDS = ("one_axis", "scheil", "binary", "ternary", "isopleth")
DIAGRAMS = ("binary", "ternary")


@dataclass(frozen=True)
class Axis:
    variable: str  # only "T" for now
    start: float
    stop: float
    step: float


@dataclass(frozen=True)
class OneAxisAnalysis:
    """ "One Axis" calculation: fixed composition and one varying axis."""

    axis: Axis  # temperature in K
    composition_basis: str  # "mole" or "mass"
    composition: dict[str, float]  # fractions (0-1) of the independent elements
    balance: str
    pressure: float = 101325.0  # Pa
    moles: float = 1.0
    phase_amount: str = "mole"  # basis of the phase amounts in the result
    check_stability: bool = False  # recompute sample points to detect metastable stretches
    kind: str = "one_axis"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ScheilAnalysis:
    """Scheil-Gulliver solidification, starting at the liquidus."""

    composition_basis: str  # "mole" or "mass"
    composition: dict[str, float]  # fractions (0-1) of the independent elements
    balance: str
    liquid_phase: str = "LIQUID"
    step: float = 1.0  # K
    stop_liquid: float = 1e-4  # liquid fraction that ends the simulation
    compare_equilibrium: bool = True
    pressure: float = 101325.0  # Pa
    phase_amount: str = "mole"
    kind: str = "scheil"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class BinaryAnalysis:
    """Binary phase diagram: temperature against the mole fraction of one element."""

    x_element: str
    other: str
    axis: Axis  # temperature in K
    composition_step: float = 0.02  # mole fraction
    pressure: float = 101325.0  # Pa
    phase_amount: str = "mole"  # composition basis used to display the result
    kind: str = "binary"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class TernaryAnalysis:
    """Isothermal section of a ternary system."""

    x_element: str  # bottom-right corner
    y_element: str  # top corner
    other: str  # bottom-left corner
    temperature: float  # K
    composition_step: float = 0.02  # mole fraction
    pressure: float = 101325.0  # Pa
    phase_amount: str = "mole"
    kind: str = "ternary"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class IsoplethAnalysis:
    """Material to material: temperature against the fraction of material B in mixtures of
    two materials of fixed composition."""

    composition_basis: str  # "mole" or "mass": of the materials and of the axis
    material_a: dict[str, float]  # fractions (0-1) of the elements present
    material_b: dict[str, float]
    balance_a: str
    balance_b: str
    axis: Axis  # temperature in K
    composition_step: float = 0.02  # fraction of material B
    pressure: float = 101325.0  # Pa
    phase_amount: str = "mole"  # not used: the result holds both bases
    kind: str = "isopleth"

    def to_dict(self) -> dict:
        return asdict(self)


Analysis = OneAxisAnalysis | ScheilAnalysis | BinaryAnalysis | TernaryAnalysis | IsoplethAnalysis


def default_axes(elements: Sequence[str], x: str = "", y: str = "") -> tuple[str, str]:
    """Elements on the x and y axes of a diagram: the chosen ones, if valid.

    The element left out (the first of the others, preferably iron) is the dependent one.
    """
    dependent = "FE" if "FE" in elements else next(iter(elements), "")
    free = [el for el in elements if el != dependent]
    x = x if x in elements else next(iter(free), "")
    y = y if y in elements and y != x else next((el for el in free if el != x), "")
    if y == "":
        y = next((el for el in elements if el != x), "")
    return x, y


def default_liquid(phases: Sequence[str], chosen: str = "") -> str:
    """The chosen liquid phase, if available; otherwise the most likely one (or empty)."""
    if chosen in phases:
        return chosen
    if "LIQUID" in phases:
        return "LIQUID"
    return next((name for name in phases if "LIQ" in name), "")


@dataclass(frozen=True)
class CalculationRequest:
    """Everything a backend needs to run a calculation."""

    system: SystemDefinition
    analysis: Analysis

    def to_dict(self) -> dict:
        return {"system": self.system.to_dict(), "analysis": self.analysis.to_dict()}


def parse_number(value) -> float | None:
    """Converts typed text into a number, accepting a decimal comma."""
    if value is None:
        return None
    try:
        number = float(str(value).strip().replace(",", "."))
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def format_number(value: float, digits: int = 10) -> str:
    return f"{value:.{digits}g}"


@dataclass
class AnalysisDraft:
    """A single form for all analyses: the composition is shared."""

    kind: str = "one_axis"
    composition_unit: str = "mass_percent"
    composition: dict[str, str] = field(default_factory=dict)
    balance: str = ""
    temperature_unit: str = "C"
    start: str = "300"
    stop: str = "1600"
    step: str = "10"
    pressure: str = "101325"
    phase_amount: str = "mole"
    check_stability: bool = False  # One Axis only
    # Scheil
    liquid_phase: str = ""  # empty: automatic choice
    scheil_step: str = "1"  # K
    stop_liquid: str = "0.01"  # % of liquid
    compare_equilibrium: bool = True
    # phase diagrams (temperature limits and step of the binary are those above)
    x_element: str = ""  # empty: automatic choice
    y_element: str = ""
    composition_step: str = "2"  # mol %
    isotherm: str = "800"  # temperature of the ternary section
    # material to material: each with its own balance; a blank amount means none
    material_a: dict[str, str] = field(default_factory=dict)
    material_b: dict[str, str] = field(default_factory=dict)
    balance_a: str = ""
    balance_b: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def update(self, patch: Mapping, molar_masses: Mapping[str, float]) -> None:
        unknown = set(patch) - {f.name for f in fields(self)}
        if unknown:
            raise ValueError(f"Unknown analysis fields: {', '.join(sorted(unknown))}")
        choices = {
            "kind": KINDS,
            "composition_unit": COMPOSITION_UNITS,
            "temperature_unit": TEMPERATURE_UNITS,
            "phase_amount": PHASE_AMOUNTS,
        }
        for name, allowed in choices.items():
            if name in patch and patch[name] not in allowed:
                raise ValueError(f"Invalid value for {name}: {patch[name]!r}")
        # Units first (they convert what is already typed), then the values.
        if "temperature_unit" in patch:
            self._convert_temperature(patch["temperature_unit"])
        if "composition_unit" in patch:
            self._convert_composition(patch["composition_unit"], molar_masses)
        if "balance" in patch:
            self._change_balance(str(patch["balance"]).upper())
        for side in ("a", "b"):
            if f"balance_{side}" in patch:
                self._change_material_balance(side, str(patch[f"balance_{side}"]).upper())
        for name, value in patch.items():
            if name in ("composition", "material_a", "material_b"):
                getattr(self, name).update({k.upper(): str(v) for k, v in value.items()})
            elif name in ("check_stability", "compare_equilibrium"):
                setattr(self, name, bool(value))
            elif name in ("liquid_phase", "x_element", "y_element"):
                setattr(self, name, str(value).upper())
            elif name not in (
                "temperature_unit",
                "composition_unit",
                "balance",
                "balance_a",
                "balance_b",
            ):
                setattr(self, name, str(value))

    def sync_elements(self, elements: Sequence[str]) -> None:
        """Keeps balance and composition consistent with the selected elements."""
        if self.balance not in elements:
            self.balance = "FE" if "FE" in elements else next(iter(elements), "")
        self.composition = {
            el: self.composition.get(el, "") for el in elements if el != self.balance
        }
        if self.balance_a not in elements:
            self.balance_a = "FE" if "FE" in elements else next(iter(elements), "")
        if self.balance_b not in elements:
            others = [el for el in elements if el != self.balance_a]
            self.balance_b = "NI" if "NI" in others else next(iter(others), self.balance_a)
        for side in ("a", "b"):
            values, balance = getattr(self, f"material_{side}"), getattr(self, f"balance_{side}")
            kept = {el: values.get(el, "") for el in elements if el != balance}
            setattr(self, f"material_{side}", kept)

    def balance_value(self) -> float | None:
        """Amount of the balance element, in the current unit."""
        values = [parse_number(v) for v in self.composition.values()]
        if any(v is None for v in values):
            return None
        return COMPOSITION_UNITS[self.composition_unit][1] - sum(values)

    def material_balance(self, side: str) -> float | None:
        """Amount of the balance element of material ``"a"`` or ``"b"``; blanks count as 0."""
        texts = getattr(self, f"material_{side}").values()
        values = [parse_number(v) if v.strip() else 0.0 for v in texts]
        if any(v is None for v in values):
            return None
        # Rounded so that, e.g., 33.3 + 66.7 leaves exactly nothing.
        return round(COMPOSITION_UNITS[self.composition_unit][1] - sum(values), 9) + 0.0

    def _change_material_balance(self, side: str, element: str) -> None:
        previous = getattr(self, f"balance_{side}")
        if element == previous:
            return
        rest = self.material_balance(side)
        values = getattr(self, f"material_{side}")
        # Nothing typed yet: there is no amount to hand over to the previous balance.
        typed = any(v.strip() for v in values.values())
        values.pop(element, None)
        setattr(self, f"balance_{side}", element)
        if previous:
            known = typed and rest is not None and rest > 0
            values[previous] = format_number(rest) if known else ""

    def _change_balance(self, element: str) -> None:
        if element == self.balance:
            return
        previous, rest = self.balance, self.balance_value()
        self.balance = element
        self.composition.pop(element, None)
        if previous:
            known = rest is not None and rest > 0
            self.composition[previous] = format_number(rest) if known else ""

    def _convert_temperature(self, unit: str) -> None:
        delta = TEMPERATURE_UNITS[self.temperature_unit] - TEMPERATURE_UNITS[unit]
        for name in ("start", "stop", "isotherm"):
            value = parse_number(getattr(self, name))
            if value is not None:
                setattr(self, name, format_number(value + delta))
        self.temperature_unit = unit

    def _convert_composition(self, unit: str, molar_masses: Mapping[str, float]) -> None:
        if unit == self.composition_unit:
            return
        old_basis, old_scale = COMPOSITION_UNITS[self.composition_unit]
        new_basis, new_scale = COMPOSITION_UNITS[unit]
        # Each composition is converted on its own, all from the current unit.
        values = {k: parse_number(v) for k, v in self.composition.items()}
        if old_basis == new_basis:
            for element, value in values.items():
                if value is not None:
                    self.composition[element] = format_number(value / old_scale * new_scale)
        else:
            rest = self.balance_value()
            elements = [*values, self.balance]
            convertible = (
                rest is not None
                and rest >= 0
                and all(v >= 0 for v in values.values())
                and all(molar_masses.get(el, 0) > 0 for el in elements)
            )
            if convertible:
                values[self.balance] = rest
                power = 1 if new_basis == "mass" else -1
                weighted = {el: x * molar_masses[el] ** power for el, x in values.items()}
                total = sum(weighted.values())
                self.composition = {
                    el: format_number(weighted[el] / total * new_scale, 6)
                    for el in self.composition
                }
            else:
                # No way to convert: clearing is better than silently reinterpreting.
                self.composition = dict.fromkeys(self.composition, "")
        for side in ("a", "b"):
            self._convert_material(side, unit, molar_masses)
        self.composition_unit = unit

    def _convert_material(self, side: str, unit: str, molar_masses: Mapping[str, float]) -> None:
        old_basis, old_scale = COMPOSITION_UNITS[self.composition_unit]
        new_basis, new_scale = COMPOSITION_UNITS[unit]
        texts = getattr(self, f"material_{side}")
        rest = self.material_balance(side)
        balance = getattr(self, f"balance_{side}")
        values = {el: parse_number(v) for el, v in texts.items() if v.strip()}
        power = 0 if old_basis == new_basis else 1 if new_basis == "mass" else -1
        convertible = (
            rest is not None
            and rest >= 0
            and all(v >= 0 for v in values.values())
            and (not power or all(molar_masses.get(el, 0) > 0 for el in [*values, balance]))
        )
        if not convertible:
            converted = dict.fromkeys(texts, "")
        else:
            amounts = {**values, balance: rest}
            weighted = {
                el: x * (molar_masses[el] ** power if power else 1) for el, x in amounts.items()
            }
            total = sum(weighted.values()) if power else old_scale
            converted = {
                el: format_number(weighted[el] / total * new_scale, 6) if el in values else ""
                for el in texts
            }
        setattr(self, f"material_{side}", converted)

    def build(
        self, elements: Sequence[str], phases: Sequence[str] = ()
    ) -> tuple[Analysis | None, list[Issue]]:
        """Validates the draft for the current ``kind``."""
        issues: list[Issue] = []
        if self.kind in DIAGRAMS:
            return self._build_diagram(elements, issues)
        if self.kind == "isopleth":
            return self._build_isopleth(elements, issues)
        composition = self._build_composition(elements, issues)
        if self.kind == "scheil":
            return self._build_scheil(elements, phases, composition, issues)
        return self._build_one_axis(composition, issues)

    def _build_composition(self, elements: Sequence[str], issues: list) -> dict[str, float]:
        scale = COMPOSITION_UNITS[self.composition_unit][1]
        composition: dict[str, float] = {}
        if not elements:
            issues.append(Issue("elements", "Select at least one element."))
            return composition
        for element in elements:
            if element == self.balance:
                continue
            value = parse_number(self.composition.get(element))
            if value is None or not 0 < value < scale:
                message = f"Enter the amount of {element.title()} between 0 and {scale:g}."
                issues.append(Issue(f"composition.{element}", message))
            else:
                composition[element] = value / scale
        if self.balance not in elements:
            issues.append(Issue("balance", "Choose the balance element."))
        elif sum(composition.values()) >= 1:
            message = f"No amount is left for the balance ({self.balance.title()})."
            issues.append(Issue("composition", message))
        return composition

    def _temperature_axis(self, issues: list) -> Axis | None:
        offset = TEMPERATURE_UNITS[self.temperature_unit]
        start, stop, step = (parse_number(getattr(self, n)) for n in ("start", "stop", "step"))
        count = len(issues)
        if start is None or start + offset <= 0:
            issues.append(Issue("start", "Invalid start temperature (must be > 0 K)."))
        if stop is None or (start is not None and stop <= start):
            issues.append(Issue("stop", "The final temperature must be above the initial one."))
        if step is None or step <= 0:
            issues.append(Issue("step", "The step must be positive."))
        elif start is not None and stop is not None and stop > start and step > stop - start:
            issues.append(Issue("step", "The step is larger than the interval."))
        if len(issues) > count:
            return None
        return Axis("T", start + offset, stop + offset, step)

    def _pressure(self, issues: list) -> float | None:
        pressure = parse_number(self.pressure)
        if pressure is None or pressure <= 0:
            issues.append(Issue("pressure", "The pressure must be positive."))
        return pressure

    def _build_one_axis(self, composition, issues):
        axis = self._temperature_axis(issues)
        pressure = self._pressure(issues)
        if issues:
            return None, issues
        analysis = OneAxisAnalysis(
            axis=axis,
            composition_basis=COMPOSITION_UNITS[self.composition_unit][0],
            composition=composition,
            balance=self.balance,
            pressure=pressure,
            phase_amount=self.phase_amount,
            check_stability=self.check_stability,
        )
        return analysis, []

    def _build_material(self, side: str, elements: Sequence[str], issues: list) -> dict:
        scale = COMPOSITION_UNITS[self.composition_unit][1]
        name, field_name = side.upper(), f"material_{side}"
        texts = getattr(self, field_name)
        balance = getattr(self, f"balance_{side}")
        material: dict[str, float] = {}
        for element in elements:
            text = texts.get(element, "").strip()
            if element == balance or not text:
                continue
            value = parse_number(text)
            if value is None or not 0 <= value <= scale:
                message = f"Material {name}: {element.title()} must be between 0 and {scale:g}."
                issues.append(Issue(f"{field_name}.{element}", message))
            elif value > 0:
                material[element] = value / scale
        if balance not in elements:
            issues.append(Issue(f"balance_{side}", f"Choose the balance of material {name}."))
        elif (rest := 1 - sum(material.values())) < -1e-9:
            message = f"Material {name}: the amounts add up to more than {scale:g}."
            issues.append(Issue(field_name, message))
        elif rest > 1e-9:  # none left is fine: the material does not have the balance element
            material[balance] = rest
        return material

    def _build_isopleth(self, elements: Sequence[str], issues: list):
        if len(elements) < 2:
            issues.append(Issue("elements", "Material to material needs at least 2 elements."))
            return None, issues
        a = self._build_material("a", elements, issues)
        b = self._build_material("b", elements, issues)
        axis = self._temperature_axis(issues)
        step = parse_number(self.composition_step)
        if step is None or not 0.1 <= step <= 10:
            message = "The composition step must be between 0.1 and 10 %."
            issues.append(Issue("composition_step", message))
        pressure = self._pressure(issues)
        if not issues:
            unused = [el.title() for el in elements if el not in a and el not in b]
            if unused:
                message = (
                    f"{', '.join(unused)}: in neither material. Give an amount or remove it "
                    "from the system."
                )
                issues.append(Issue("elements", message))
            elif all(abs(a.get(el, 0) - b.get(el, 0)) < 1e-9 for el in elements):
                issues.append(Issue("material_b", "The two materials have the same composition."))
        if issues:
            return None, issues
        analysis = IsoplethAnalysis(
            composition_basis=COMPOSITION_UNITS[self.composition_unit][0],
            material_a=a,
            material_b=b,
            balance_a=self.balance_a,
            balance_b=self.balance_b,
            axis=axis,
            composition_step=step / 100,
            pressure=pressure,
        )
        return analysis, []

    def _build_diagram(self, elements: Sequence[str], issues: list):
        wanted = 2 if self.kind == "binary" else 3
        if len(elements) != wanted:
            message = (
                f"A {self.kind} diagram needs exactly {wanted} elements in the system "
                f"({len(elements)} selected)."
            )
            issues.append(Issue("elements", message))
        step = parse_number(self.composition_step)
        if step is None or not 0.1 <= step <= 10:
            message = "The composition step must be between 0.1 and 10 mol %."
            issues.append(Issue("composition_step", message))
        axis, temperature = None, None
        if self.kind == "binary":
            axis = self._temperature_axis(issues)
        else:
            value = parse_number(self.isotherm)
            if value is None or value + TEMPERATURE_UNITS[self.temperature_unit] <= 0:
                issues.append(Issue("isotherm", "Invalid temperature (must be > 0 K)."))
            else:
                temperature = value + TEMPERATURE_UNITS[self.temperature_unit]
        pressure = self._pressure(issues)
        if issues:
            return None, issues
        x, y = default_axes(elements, self.x_element, self.y_element)
        common = {
            "composition_step": step / 100,
            "pressure": pressure,
            "phase_amount": self.phase_amount,
        }
        if self.kind == "binary":
            other = next(el for el in elements if el != x)
            return BinaryAnalysis(x, other, axis, **common), []
        other = next(el for el in elements if el not in (x, y))
        return TernaryAnalysis(x, y, other, temperature, **common), []

    def _build_scheil(self, elements, phases, composition, issues):
        if len(elements) == 1:
            issues.append(Issue("elements", "Scheil analysis needs at least 2 elements."))
        liquid = default_liquid(phases, self.liquid_phase)
        if not liquid:
            issues.append(Issue("liquid_phase", "Include the liquid phase in the system phases."))
        step = parse_number(self.scheil_step)
        if step is None or not 0 < step <= 50:
            issues.append(Issue("scheil_step", "The temperature step must be between 0 and 50."))
        stop = parse_number(self.stop_liquid)
        if stop is None or not 0 < stop <= 50:
            message = "The final liquid must be between 0 and 50 %."
            issues.append(Issue("stop_liquid", message))
        if issues:
            return None, issues
        analysis = ScheilAnalysis(
            composition_basis=COMPOSITION_UNITS[self.composition_unit][0],
            composition=composition,
            balance=self.balance,
            liquid_phase=liquid,
            step=step,
            stop_liquid=stop / 100,
            compare_equilibrium=self.compare_equilibrium,
            phase_amount=self.phase_amount,
        )
        return analysis, []
