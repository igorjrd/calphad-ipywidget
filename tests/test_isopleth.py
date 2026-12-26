import warnings
from pathlib import Path

import matplotlib
import numpy as np
import pytest

from calphad_ipywidget import CalphadWidget, IsoplethResult
from calphad_ipywidget.core.analysis import AnalysisDraft

matplotlib.use("Agg")

MASSES = {"AL": 26.98, "CU": 63.55, "SI": 28.09, "FE": 55.845, "CR": 51.996}


def draft(elements, **patch):
    analysis = AnalysisDraft()
    analysis.sync_elements(elements)
    analysis.update({"kind": "isopleth"}, MASSES)
    analysis.sync_elements(elements)
    analysis.update(patch, MASSES)
    analysis.sync_elements(elements)
    return analysis


def databases():
    import pycalphad

    return Path(pycalphad.__file__).parent / "tests" / "databases"


def test_materials_are_built_with_their_own_balance():
    analysis = draft(
        ["AL", "CU", "SI"],
        balance_a="Al",
        balance_b="Al",
        material_a={"Cu": "4"},
        material_b={"Si": "7,5"},
    )
    built, issues = analysis.build(["AL", "CU", "SI"])
    assert issues == []
    assert built.composition_basis == "mass"
    assert built.material_a == pytest.approx({"CU": 0.04, "AL": 0.96})
    assert built.material_b == pytest.approx({"SI": 0.075, "AL": 0.925})


@pytest.mark.parametrize(
    ("patch", "field"),
    [
        ({"material_a": {"Si": "4"}, "material_b": {"Si": "4"}}, "elements"),  # no Cu
        (
            {"material_a": {"Si": "4", "Cu": "1"}, "material_b": {"Si": "4", "Cu": "1"}},
            "material_b",
        ),
        ({"material_a": {"Cu": "101"}}, "material_a.CU"),
        ({"material_a": {"Cu": "60", "Si": "41"}}, "material_a"),
        ({"material_a": {"Cu": "4"}, "material_b": {"Cu": "8"}}, "elements"),  # no Si at all
    ],
)
def test_invalid_materials(patch, field):
    analysis = draft(["AL", "CU", "SI"], balance_a="Al", balance_b="Al", **patch)
    built, issues = analysis.build(["AL", "CU", "SI"])
    assert built is None
    assert field in [issue.field for issue in issues]


def test_unit_and_balance_changes_keep_the_materials():
    analysis = draft(["CR", "FE"], balance_a="Fe", balance_b="Fe", material_a={"Cr": "18"})
    analysis.update({"composition_unit": "mole_percent"}, MASSES)
    assert float(analysis.material_a["CR"]) == pytest.approx(19.0782, abs=1e-3)
    assert analysis.material_b == {"CR": ""}
    analysis.update({"balance_a": "Cr"}, MASSES)
    assert float(analysis.material_a["FE"]) == pytest.approx(80.9218, abs=1e-3)
    analysis.update({"balance_b": "Cr"}, MASSES)
    assert analysis.material_b == {"FE": ""}  # nothing typed, nothing handed over


@pytest.fixture(scope="module")
def cast_alloys():
    """Al-4Cu to Al-7Si, in mass percent."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        widget = CalphadWidget(databases() / "COST507.tdb", elements=["Al", "Cu", "Si"])
        widget.set_isopleth(
            balance_a="Al",
            balance_b="Al",
            material_a={"Cu": 4},
            material_b={"Si": 7},
            start=400,
            stop=700,
            step=10,
        )
        widget.run()
    return widget


def test_lines_are_where_the_phase_has_zero_amount(cast_alloys):
    """Checked with equilibria written in element mass fractions, without components."""
    from pycalphad import Database, Workspace
    from pycalphad import variables as v

    result = cast_alloys.result
    assert isinstance(result, IsoplethResult)
    assert {"LIQUID", "FCC_A1"} <= set(result.phase_names)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        dbf = Database(str(databases() / "COST507.tdb"))
        checked = 0
        for line in result.lines:
            middle = len(line.w) // 2
            fraction, temperature = line.w[middle], line.temperatures[middle]
            if not 0.02 < fraction < 0.98:
                continue
            reference = Workspace(
                dbf,
                ["AL", "CU", "SI", "VA"],
                list(result.request.system.phases),
                {
                    v.T: temperature,
                    v.P: 101325,
                    v.N: 1,
                    v.W("CU"): 0.04 * (1 - fraction),
                    v.W("SI"): 0.07 * fraction,
                },
            )
            amounts = {cs.phase_record.phase_name: cs.NP for cs in reference.get_composition_sets()}
            assert set(amounts) <= {line.zero_phase, *line.phases}
            assert amounts.get(line.zero_phase, 0) < 2e-3
            checked += 1
    assert checked >= 3


def test_outputs(cast_alloys, tmp_path):
    result = cast_alloys.result
    assert cast_alloys.result_data["lines"]
    header, *rows = result.table()
    assert header == ["line", "zero_phase", "other_phases", "w_B", "T_C"]
    assert len(rows) == sum(len(line.w) for line in result.lines)
    assert result.table(amount="mole")[0][3] == "x_B"
    assert result.to_csv(tmp_path / "section.csv").startswith("line,")
    axes = cast_alloys.plot()
    assert axes.get_xlabel() == "Mass fraction of Al-7Si"
    assert axes.get_title() == "Al-4Cu to Al-7Si (wt %)"
    assert cast_alloys.plot(x_range=(0.2, 0.5)).get_xlim() == (0.2, 0.5)


def test_binary_limit_matches_the_eutectic():
    """From Pb-10Sn to pure Sn, the invariant is the Pb-Sn eutectic."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        widget = CalphadWidget(databases() / "pbsn.tdb", elements=["Pb", "Sn"])
        widget.set_isopleth(
            composition_unit="mole_percent",
            balance_a="Pb",
            material_a={"Sn": 10},
            balance_b="Sn",
            temperature_unit="K",
            start=300,
            stop=650,
            step=10,
        )
        result = widget.run()
    (invariant,) = result.invariants
    assert invariant.temperature == pytest.approx(454.6, abs=0.5)
    assert invariant.phases == ("BCT_A5", "FCC_A1", "LIQUID")
    # in Sn mole fraction, the segment goes from FCC (0.263) to BCT (0.976)
    ends = [0.1 + 0.9 * x for x in invariant.x]
    np.testing.assert_allclose(ends, [0.263, 0.976], atol=2e-3)


@pytest.mark.parametrize(
    ("unit", "material_b", "expected"),
    [
        ("mass_percent", {"Cr": "20", "Ni": "80"}, {"CR": 0.2, "NI": 0.8}),  # no Fe left
        ("mass_percent", {"Ni": "100"}, {"NI": 1.0}),
        ("mass_percent", {"Cr": "33.3", "Ni": "66.7"}, {"CR": 0.333, "NI": 0.667}),
        ("mole_fraction", {"Cr": "0.1", "Ni": "0.9"}, {"CR": 0.1, "NI": 0.9}),
    ],
)
def test_material_without_its_balance_element(unit, material_b, expected):
    elements = ["CR", "FE", "NI"]
    analysis = draft(elements, balance_a="Fe", balance_b="Fe")
    analysis.update({"composition_unit": unit}, MASSES | {"NI": 58.69})
    scale = 1 if "fraction" in unit else 100
    analysis.update({"material_a": {"Cr": str(0.18 * scale), "Ni": str(0.08 * scale)}}, MASSES)
    analysis.update({"material_b": material_b}, MASSES)
    assert analysis.material_balance("b") == 0
    built, issues = analysis.build(elements)
    assert issues == []
    assert built.material_b == pytest.approx(expected)


def test_section_to_a_material_without_iron():
    """Fe-18Cr-8Ni to Ni-20Cr."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        widget = CalphadWidget(databases() / "COST507.tdb", elements=["Cr", "Fe", "Ni"])
        widget.set_isopleth(
            balance_a="Fe",
            material_a={"Cr": 18, "Ni": 8},
            balance_b="Fe",
            material_b={"Cr": 20, "Ni": 80},
            start=900,
            stop=1700,
            step=20,
        )
        result = widget.run()
    assert result.lines
    assert result.material_label("b") == "Ni-20Cr"
    assert result.plot().get_xlabel() == "Mass fraction of Ni-20Cr"


def test_material_lacking_several_elements():
    """pycalphad fails to list the invariants of this map when asked for all at once."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        widget = CalphadWidget(databases() / "COST507.tdb", elements=["Al", "Cu", "Si"])
        widget.set_isopleth(
            balance_a="Al",
            balance_b="Al",
            material_a={"Cu": 4, "Si": 1},
            material_b={"Si": 100},
            start=300,
            stop=1500,
            step=10,
        )
        result = widget.run()
    assert result.lines
    assert result.material_label("b") == "Si"
