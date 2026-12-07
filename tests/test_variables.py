import json
import warnings
from pathlib import Path

import matplotlib
import pycalphad
import pytest
from pycalphad import Workspace
from pycalphad import variables as v

from calphad_ipywidget import CalphadWidget
from calphad_ipywidget.core.analysis import AnalysisDraft, CalculationRequest
from calphad_ipywidget.core.results import Equilibrium, PhaseState, build_step_result
from calphad_ipywidget.core.system import SystemDefinition
from calphad_ipywidget.core.variables import ExpressionError, parse

matplotlib.use("Agg")

DATABASES = Path(pycalphad.__file__).parent / "tests" / "databases"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "__import__('os')",
        "H.real",
        "open(H)",
        "H if T else S",
        "'a'",
        "_0",
        "H[0]",
        "NP()",
        "MU(A,B)",
        "foo + 1",
        "1" + "+1" * 300,
    ],
)
def test_only_arithmetic_is_accepted(text):
    with pytest.raises(ExpressionError):
        parse(text)


def test_parsing():
    assert parse(" np(fcc_a1) ").text == "NP(FCC_A1)"
    assert parse("H").unit == "J/mol"
    assert parse("H/M").unit == ""
    assert parse("X(FCC_A1#2, cr)").description == "Mole fraction of Cr in FCC_A1#2"
    names = [str(item) for item in parse("X(A,CR)/X(CR) + exp(1e-3*T) - TC + H(A)").variables]
    assert names == ["X(A,CR)", "X(CR)", "H(A)", "T", "TC"]


def synthetic():
    draft = AnalysisDraft()
    draft.sync_elements(["CR", "FE"])
    draft.update({"composition": {"CR": "50"}, "composition_unit": "mole_percent"}, {})
    analysis, _ = draft.build(["CR", "FE"], ["A", "B"])
    request = CalculationRequest(SystemDefinition("x", ("CR", "FE"), ("A", "B")), analysis)
    one = Equilibrium(
        1000, (PhaseState("A", 1.0, (0.5, 0.5), 54.0, {"H": 10.0}),), {"H": 10.0, "CP": 2.0}
    )
    two = Equilibrium(
        1100,
        (
            PhaseState("A", 0.5, (0.2, 0.8), 55.0, {"H": 20.0}),
            PhaseState("B", 0.5, (0.8, 0.2), 53.0, {"H": 40.0}),
        ),
        {"H": 30.0, "CP": float("nan")},
    )
    return build_step_result(request, [[one], [two]])


def test_values_of_variables_and_expressions():
    result = synthetic()
    assert result.values("T") == (1000, 1100)
    assert result.values("TC")[0] == pytest.approx(726.85)
    assert result.values("NP(B)") == (0.0, 0.5)
    assert result.values("H(B)") == (None, 40.0)
    assert result.values("CP") == (2.0, None)
    assert result.values("X(CR)") == pytest.approx((0.5, 0.5))
    assert result.values("X(B,CR)/X(CR)") == (None, pytest.approx(1.6))
    assert result.values("M") == pytest.approx((54.0, 54.0))
    assert result.values("H/NP(B)") == (None, 60.0)  # division by zero
    assert result.values("ln(-H)") == (None, None)
    assert result.values("10**10**H") == (None, None)  # overflow
    assert result.values("max(H, 20)") == (20.0, 30.0)
    assert "H(A)" in result.variables()
    json.dumps(result.to_dict(), allow_nan=False)


@pytest.mark.parametrize("text", ["NP(C)", "X(NI)", "S", "MU(CR)"])
def test_unavailable_variables(text):
    with pytest.raises(ExpressionError):
        synthetic().values(text)


@pytest.fixture(scope="module")
def lead_tin():
    warnings.simplefilter("ignore")
    widget = CalphadWidget(DATABASES / "pbsn.tdb", elements=["Pb", "Sn"])
    widget.set_one_axis(
        composition={"Sn": 50},
        composition_unit="mole_percent",
        temperature_unit="K",
        start=300,
        stop=650,
        step=10,
    )
    return widget, widget.run()


def test_properties_match_an_independent_equilibrium(lead_tin):
    widget, result = lead_tin
    database = widget._controller._handle().database
    index = 4
    temperature = result.temperatures[index]
    reference = Workspace(
        database,
        ["PB", "SN", "VA"],
        list(result.request.system.phases),
        {v.T: temperature, v.P: 101325, v.N: 1, v.X("SN"): 0.5},
    )
    for ours, theirs in (("H", "HM"), ("S", "SM"), ("CP", "HM.T"), ("MU(SN)", "MU(SN)")):
        assert result.values(ours)[index] == pytest.approx(float(reference.get(theirs).item()))
    pure = Workspace(database, ["SN", "VA"], ["BCT_A5"], {v.T: temperature, v.P: 101325, v.N: 1})
    exponent = (result.values("MU(SN)")[index] - float(pure.get("MU(SN)").item())) / (
        float(v.R) * temperature
    )
    assert result.values("AC(SN)")[index] == pytest.approx(2.718281828459045**exponent)


def test_heat_capacity_is_undefined_exactly_at_a_transition(lead_tin):
    _, result = lead_tin
    liquidus = result.transitions[-1].temperature
    near = [
        (t, value)
        for t, value in zip(result.temperatures, result.values("CP"), strict=True)
        if abs(t - liquidus) < 0.01
    ]
    assert any(value is None for _, value in near)
    # no spurious low value on the two-phase side
    below = [
        value
        for t, value in zip(result.temperatures, result.values("CP"), strict=True)
        if liquidus - 8 < t < liquidus - 0.01 and value is not None
    ]
    assert min(below) > 60


def test_exports_and_plot_with_free_axes(lead_tin):
    widget, result = lead_tin
    header, *rows = result.table(columns=["H", "NP(LIQUID)"], temperature_unit="C")
    assert header == ["T_C", "H", "NP(LIQUID)"]
    assert rows[0][0] == pytest.approx(result.temperatures[0] - 273.15)
    assert list(result.to_dataframe(columns="H/M").columns) == ["T_C", "H/M"]
    axes = result.plot(y=["H", "H(FCC_A1)"])
    assert axes.get_ylabel() == "J/mol"
    assert widget.plot(x="NP(LIQUID)", y="H").get_xlabel() == "Mole fraction of phase LIQUID"


def test_single_element():
    widget = CalphadWidget(DATABASES / "pbsn.tdb", elements=["Pb"])
    widget.set_one_axis(composition={}, temperature_unit="K", start=300, stop=700, step=50)
    result = widget.run()
    assert result.values("MU(PB)") == result.values("G")


def test_free_plot_through_the_interface(lead_tin):
    widget, _ = lead_tin
    widget._on_message(
        widget, {"command": "set_plot", "payload": {"y": "CP; nonsense; AC(PB)"}}, []
    )
    data = widget.plot_data
    assert [curve["name"] for curve in data["series"]] == ["CP", "AC(PB)"]
    assert "nonsense" in data["errors"][0]
    assert data["x"]["name"] == "T"
    assert widget.state["plot"] == {"x": "T", "y": ["CP", "nonsense", "AC(PB)"]}
    json.dumps(data, allow_nan=False)
    widget.set_plot(x="NP(LIQUID)", y=["H"])
    assert widget.plot_data["x"]["name"] == "NP(LIQUID)"
