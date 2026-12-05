import json
import subprocess
import sys
from pathlib import Path

import pytest

from pycalphad_widgets import CalphadWidget, ValidationError
from pycalphad_widgets.backends.pycalphad_backend import PycalphadBackend
from pycalphad_widgets.controller import Controller
from pycalphad_widgets.core.catalog import DatabaseCatalog

DEMO = Path(__file__).parent.parent / "examples" / "demo.tdb"


@pytest.fixture
def controller():
    controller = Controller(PycalphadBackend(), DatabaseCatalog.from_any(DEMO))
    controller.select_database("demo.tdb")
    return controller


def phases(controller):
    return {p["name"]: p for p in controller.view()["phases"]}


def test_database_description(controller):
    info = controller.info
    assert info.elements == ("C", "CR", "FE", "MN", "NI")
    assert info.has_vacancy and info.has_electron
    assert "FICTITIOUS" in info.description


def test_phases_follow_the_selected_elements(controller):
    controller.set_elements(["fe", "cr"])
    assert set(phases(controller)) == {"BCC_A2", "BCC_B2", "FCC_A1", "LIQUID", "SIGMA"}
    controller.toggle_element("C")
    assert {"CEMENTITE", "GRAPHITE", "M23C6"} <= set(phases(controller))
    assert phases(controller)["BCC_A2"]["constituents"] == (("CR", "FE"), ("C", "VA"))


def test_order_disorder_pair(controller):
    controller.set_elements(["FE", "CR"])
    rows = phases(controller)
    assert rows["BCC_B2"]["disordered_partner"] == "BCC_A2"
    assert rows["BCC_A2"]["covered"]
    assert "BCC_A2" not in controller.system().phases
    controller.set_phases(["BCC_B2"], False)
    assert "BCC_A2" in controller.system().phases
    assert not phases(controller)["BCC_A2"]["covered"]


def test_excluded_phases_survive_element_changes(controller):
    controller.set_elements(["FE", "CR"])
    controller.set_phases(["SIGMA"], False)
    controller.toggle_element("NI")
    assert "SIGMA" not in controller.system().phases
    assert "LIQUID" in controller.system().phases


def test_request_is_complete_and_serializable(controller):
    controller.set_elements(["FE", "CR", "NI"])
    with pytest.raises(ValidationError):
        controller.calculation_request()
    controller.update_analysis({"composition": {"CR": "18", "NI": "8"}})
    request = controller.calculation_request()
    assert request.system.components == ["CR", "FE", "NI", "VA"]
    view = controller.view()
    assert view["request"]["analysis"]["balance"] == "FE"
    assert view["can_run"] is True
    json.dumps(view)


def test_interface_errors_become_messages(controller):
    controller.dispatch("set_elements", {"elements": ["U"]})
    assert "U" in controller.view()["error"]
    controller.dispatch("remove_everything")  # not in the command list
    assert "Unknown command" in controller.error
    controller.dispatch("add_file", {"filename": "bad.tdb", "content": "nothing"})
    assert controller.error
    assert len(controller.sources) == 1
    assert controller.current == "db1"


def test_uploaded_file_and_removal(controller):
    controller.set_elements(["FE", "C"])
    controller.dispatch("add_file", {"filename": "copy.tdb", "content": DEMO.read_text("utf-8")})
    assert controller.error is None
    assert controller.current == "db2"
    assert controller.elements == ["C", "FE"]
    controller.remove_database("db2")
    assert controller.current is None and controller.elements == []
    json.dumps(controller.view())


def test_uploaded_catalog_cannot_use_local_paths(controller):
    content = json.dumps({"x": str(DEMO)})
    controller.dispatch("add_file", {"filename": "c.json", "content": content})
    assert "URLs" in controller.error


def test_widget_api():
    widget = CalphadWidget(DEMO, elements=["Fe", "Cr"])
    widget.set_one_axis(composition_unit="mole_percent", composition={"Cr": 20})
    request = widget.calculation_request()
    assert request.analysis.composition == {"CR": 0.2}
    assert widget.state["request"]["system"]["elements"] == ["CR", "FE"]
    assert widget._esm and widget._css


def test_widget_accepts_database_object_and_survives_bad_location():
    from pycalphad import Database

    widget = CalphadWidget(Database(str(DEMO)))
    assert widget.state["database"]["phase_count"] == 8
    broken = CalphadWidget("missing.tdb")
    assert broken.state["current"] is None
    assert "missing" in broken.state["error"]


@pytest.mark.parametrize("first", ["pycalphad", "pycalphad_widgets"])
def test_import_order_with_pycalphad_plugin_discovery(first):
    code = f"import {first}; import pycalphad; from pycalphad_widgets import CalphadWidget"
    subprocess.run([sys.executable, "-c", code], check=True)


@pytest.mark.parametrize("name", ["alcocrni.tdb", "Al-Fe_sundman2009.tdb", "COST507.tdb"])
def test_real_databases_with_crlf(tmp_path, name):
    import pycalphad

    text = (Path(pycalphad.__file__).parent / "tests" / "databases" / name).read_bytes()
    path = tmp_path / name
    path.write_bytes(text.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    controller = Controller(PycalphadBackend(), DatabaseCatalog.from_any(path))
    controller.select_database(name)
    controller.set_elements(controller.info.elements[:3])
    assert controller.system().phases
    json.dumps(controller.view())
