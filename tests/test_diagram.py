import json
from pathlib import Path

import matplotlib
import pycalphad
import pytest

from calphad_ipywidget import CalphadWidget, DiagramResult, ValidationError
from calphad_ipywidget.core.analysis import AnalysisDraft, CalculationRequest, default_axes
from calphad_ipywidget.core.diagram import PhaseEquilibrium, PhasePoint, build_diagram, triangle
from calphad_ipywidget.core.system import SystemDefinition

matplotlib.use("Agg")

DATABASES = Path(pycalphad.__file__).parent / "tests" / "databases"
DEMO = Path(__file__).parent.parent / "examples" / "demo.tdb"
ISOMORPHOUS = Path(__file__).parent / "data" / "isomorphous.tdb"


def draft(kind, elements, **fields):
    draft = AnalysisDraft()
    draft.sync_elements(elements)
    draft.update({"kind": kind, **fields}, {})
    return draft.build(elements, ["LIQUID", "FCC_A1"])


def test_default_axes():
    assert default_axes(["CR", "FE"])[0] == "CR"
    x, y = default_axes(["CR", "FE", "NI"])
    assert {x, y} == {"CR", "NI"}  # iron is the dependent element
    assert default_axes(["CR", "FE", "NI"], "NI", "CR") == ("NI", "CR")


@pytest.mark.parametrize(("kind", "count"), [("binary", 2), ("ternary", 3)])
def test_diagrams_need_an_exact_number_of_elements(kind, count):
    analysis, issues = draft(kind, ["CR", "FE", "MN", "NI"])
    assert analysis is None
    assert f"exactly {count} elements" in issues[0].message


def test_diagram_requests():
    analysis, issues = draft("binary", ["CR", "FE"], start="300", stop="1700", step="20")
    assert not issues
    assert (analysis.x_element, analysis.other) == ("CR", "FE")
    assert analysis.axis.start == pytest.approx(573.15)
    assert analysis.composition_step == pytest.approx(0.02)
    analysis, issues = draft("ternary", ["CR", "FE", "NI"], isotherm="900")
    assert not issues
    assert analysis.temperature == pytest.approx(1173.15)
    assert analysis.other == "FE"
    _, issues = draft("binary", ["CR", "FE"], composition_step="50")
    assert [i.field for i in issues] == ["composition_step"]


def synthetic(*temperatures):
    """Binary A-B with one boundary between two phases, at the given temperatures (K)."""
    analysis, _ = draft("binary", ["CR", "FE"], temperature_unit="K", start="1000", stop="1100")
    request = CalculationRequest(SystemDefinition("x", ("CR", "FE"), ("A", "B")), analysis)
    line = [
        PhaseEquilibrium(t, (PhasePoint("A", (0.2, 0.8)), PhasePoint("B", (0.6, 0.4))))
        for t in temperatures
    ]
    return build_diagram(request, [line], [], [52.0, 55.8])


def test_complete_boundary_has_no_warning():
    result = synthetic(1000, 1050, 1100)
    assert result.warnings == ()
    assert result.phase_names == ["A", "B"]
    side = result.boundaries[0].sides[0]
    assert side.w[0][0] == pytest.approx(0.2 * 52.0 / (0.2 * 52.0 + 0.8 * 55.8))


def test_boundary_stopping_halfway_is_reported():
    (warning,) = synthetic(1000, 1050).warnings
    assert "may be incomplete" in warning
    assert "A + B" in warning


def test_triangle_corners():
    assert triangle(0, 0) == (0, 0)
    assert triangle(1, 0) == (1, 0)
    assert triangle(0, 1) == pytest.approx((0.5, 0.8660254))


@pytest.fixture(scope="module")
def pbsn():
    widget = CalphadWidget(DATABASES / "pbsn.tdb", elements=["Pb", "Sn"])
    widget.set_binary(x_element="Sn", start=0, stop=350, step=10)
    return widget, widget.run()


def test_lead_tin(pbsn):
    _, result = pbsn
    assert isinstance(result, DiagramResult)
    assert {"LIQUID", "FCC_A1", "BCT_A5"} <= set(result.phase_names)
    assert result.warnings == ()
    (eutectic,) = result.invariants
    assert eutectic.temperature - 273.15 == pytest.approx(181.4, abs=1)


def test_diagram_exports(pbsn):
    widget, result = pbsn
    header, *rows = result.table()
    assert header[:3] == ["boundary", "T_C", "phase_1"]
    assert all(len(row) == len(header) for row in rows)
    assert len(result.invariant_table(amount="mass")) == 2
    assert result.to_csv().startswith("boundary,")
    assert len(result.to_dataframe()) == len(rows)
    json.dumps(result.to_dict())
    assert result.plot().get_xlabel() == "Mole fraction of Sn"
    json.dumps(widget.result_data)


def test_ternary_section():
    widget = CalphadWidget(ISOMORPHOUS, elements=["Al", "Cu", "Mg"])
    widget.set_ternary(temperature=1100, temperature_unit="K", composition_step=5)
    result = widget.run()
    assert result.kind == "ternary"
    assert set(result.phase_names) == {"LIQUID", "SOLID"}
    assert result.invariants == ()
    assert result.warnings == ()
    for boundary in result.boundaries:
        assert all(t == pytest.approx(1100) for t in boundary.temperatures)
    assert result.plot(amount="mass").get_title().startswith("Al-Cu-Mg")


def test_diagram_request_error_reaches_the_user():
    widget = CalphadWidget(DEMO, elements=["Fe", "Cr", "Ni"])
    widget.set_binary()
    with pytest.raises(ValidationError, match="exactly 2"):
        widget.run()


def test_widget_background_run_and_cancel():
    widget = CalphadWidget(DATABASES / "pbsn.tdb", elements=["Pb", "Sn"])
    widget.set_binary(x_element="Sn", start=0, stop=350, step=10)
    widget._on_message(widget, {"command": "run", "payload": {}}, [])
    widget._on_message(widget, {"command": "cancel", "payload": {}}, [])
    assert widget.wait(30)
    assert widget.state["notice"] == "Calculation cancelled."
    assert widget.result is None
    widget._on_message(widget, {"command": "run", "payload": {}}, [])
    assert widget.wait(60)
    assert widget.result is not None and not widget.state["running"]


def test_binary_plot_composition_range():
    widget = CalphadWidget(DATABASES / "pbsn.tdb", elements=["Pb", "Sn"])
    widget.set_binary(temperature_unit="K", start=300, stop=700, step=20, composition_step=5)
    result = widget.run()
    assert widget.plot().get_xlim() == (0, 1)
    assert widget.plot(x_range=(0.2, 0.6)).get_xlim() == (0.2, 0.6)
    assert widget.result is result
    for wrong in [(0.6, 0.2), (-0.1, 0.5), (0, 40)]:
        with pytest.raises(ValueError, match="x_range"):
            widget.plot(x_range=wrong)
