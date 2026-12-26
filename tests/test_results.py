import json
from pathlib import Path

import numpy as np
import pytest

from calphad_ipywidget import CalphadWidget, StepResult, ValidationError
from calphad_ipywidget.core.analysis import Axis, CalculationRequest, OneAxisAnalysis
from calphad_ipywidget.core.results import Equilibrium, PhaseState, build_step_result
from calphad_ipywidget.core.system import SystemDefinition


def request(start=300.0, stop=330.0, step=10.0):
    system = SystemDefinition("x", ("A", "B"), ("FCC", "LIQUID"), include_vacancy=False)
    analysis = OneAxisAnalysis(Axis("T", start, stop, step), "mole", {"B": 0.5}, "A")
    return CalculationRequest(system, analysis)


def state(phase, moles, x_b=0.5, mass=10.0):
    return PhaseState(phase, moles, (1 - x_b, x_b), mass)


def at(temperature, *states):
    return Equilibrium(float(temperature), states)


def test_segments_are_ordered_and_transitions_found():
    liquid = [at(330, state("LIQUID", 1.0)), at(320, state("LIQUID", 1.0))]  # going down
    mixed = [
        at(300, state("FCC", 1.0, mass=30.0)),
        at(320, state("FCC", 0.25, mass=30.0), state("LIQUID", 0.75, mass=10.0)),
    ]
    result = build_step_result(request(), [liquid, mixed])
    assert result.temperatures == (300, 320, 320, 330)
    series = {s.name: s for s in result.phases}
    assert series["FCC"].mole == (1.0, 0.25, 0.0, 0.0)
    assert series["FCC"].mass == (1.0, 0.5, 0.0, 0.0)
    (transition,) = result.transitions
    assert (transition.temperature, transition.disappears) == (320, ("FCC",))


def test_miscibility_gap_keeps_identity_when_order_changes():
    first = [at(300, state("FCC", 0.6, 0.1), state("FCC", 0.4, 0.9))]
    second = [at(310, state("FCC", 0.4, 0.88), state("FCC", 0.6, 0.12))]
    result = build_step_result(request(stop=310), [first, second])
    series = {s.name: s.mole for s in result.phases}
    assert series == {"FCC": (0.6, 0.6), "FCC#2": (0.4, 0.4)}
    assert result.transitions == ()


def test_missing_ranges_are_reported():
    result = build_step_result(request(stop=500), [[at(300, state("FCC", 1.0))]])
    assert "No result" in result.warnings[0]


def test_phase_composition_in_both_bases():
    mixed = [at(300, state("FCC", 0.5, 0.2), state("LIQUID", 0.5, 0.8))]
    single = [at(310, state("LIQUID", 1.0, 0.5))]
    result = build_step_result(request(stop=310), [mixed, single], element_masses=(10.0, 30.0))
    assert result.composition("fcc") == {"A": (0.8, None), "B": (0.2, None)}
    assert result.composition("LIQUID", "mass")["B"] == pytest.approx((24 / 26, 0.75))
    assert result.to_csv(phase="FCC", temperature_unit="K").splitlines() == [
        "T_K,x_A,x_B",
        "300.0,0.8,0.2",
    ]
    json.dumps(result.to_dict(), allow_nan=False)
    with pytest.raises(ValueError, match="not in the result"):
        result.composition("BCC")


def test_table_and_csv():
    result = build_step_result(
        request(stop=310), [[at(300, state("FCC", 1.0)), at(310, state("FCC", 1.0))]]
    )
    assert result.to_csv(temperature_unit="K").splitlines() == ["T_K,FCC", "300.0,1.0", "310.0,1.0"]
    with pytest.raises(ValueError):
        result.table(amount="volume")
    json.dumps(result.to_dict())


@pytest.fixture(scope="module")
def pbsn():
    import pycalphad

    path = Path(pycalphad.__file__).parent / "tests" / "databases" / "pbsn.tdb"
    widget = CalphadWidget(path, elements=["Pb", "Sn"])
    widget.set_one_axis(
        composition_unit="mole_fraction",
        balance="Pb",
        composition={"Sn": 0.5},
        temperature_unit="K",
        start=300,
        stop=650,
        step=5,
    )
    widget.run()
    return widget


def test_pbsn_matches_point_equilibria(pbsn):
    import pycalphad
    from pycalphad import Database, Workspace
    from pycalphad import variables as v

    result = pbsn.result
    assert isinstance(result, StepResult)
    assert result.warnings == ()
    assert result.phase_names == ["BCT_A5", "FCC_A1", "LIQUID"]
    assert result.temperatures[0] < 301 and result.temperatures[-1] > 649
    dbf = Database(str(Path(pycalphad.__file__).parent / "tests" / "databases" / "pbsn.tdb"))
    for i in range(3, len(result.temperatures) - 3, 11):
        wks = Workspace(
            dbf,
            ["PB", "SN", "VA"],
            list(result.request.system.phases),
            {v.T: result.temperatures[i], v.P: 101325, v.N: 1, v.X("SN"): 0.5},
        )
        reference = {cs.phase_record.phase_name: cs.NP for cs in wks.get_composition_sets()}
        got = {s.name: s.mole[i] for s in result.phases if s.mole[i] > 1e-6}
        assert got == pytest.approx(reference, abs=1e-4)
    totals = np.sum([s.mass for s in result.phases], axis=0)
    np.testing.assert_allclose(totals, 1.0)


def test_phase_compositions_recompose_the_alloy(pbsn):
    pbsn.run()
    result = pbsn.result
    total = sum(
        np.array(phase.mole) * np.array([v or 0.0 for v in phase.x[1]]) for phase in result.phases
    )
    np.testing.assert_allclose(total, 0.5, atol=1e-6)


def test_mass_composition_is_honoured(pbsn):
    """By mass, the phase compositions must recompose the requested alloy."""
    pbsn.set_one_axis(composition_unit="mass_percent", composition={"Sn": 40})
    assert pbsn.state["result_stale"]
    result = pbsn.run()
    assert not pbsn.state["result_stale"]
    assert result.request.analysis.composition == pytest.approx({"SN": 0.4})
    assert pbsn.result_data["temperatures"]
    sn = sum(
        np.array(phase.mass) * np.array([v or 0.0 for v in phase.w[1]]) for phase in result.phases
    )
    np.testing.assert_allclose(sn, 0.4, atol=1e-6)


def test_stale_flag_ignores_only_the_display_basis(pbsn):
    pbsn.run()
    pbsn.set_one_axis(phase_amount="mass")
    assert not pbsn.state["result_stale"]
    pbsn.set_one_axis(pressure=2e5)
    assert pbsn.state["result_stale"]


def test_plot(pbsn):
    import matplotlib

    matplotlib.use("Agg")
    axes = pbsn.plot(amount="mass")
    assert len(axes.lines) == len(pbsn.result.phases)
    axes = pbsn.plot(phase="liquid", ax=None)
    assert [line.get_label() for line in axes.lines] == ["Pb", "Sn"]


def test_run_without_composition_fails_cleanly():
    with pytest.raises(ValidationError):
        CalphadWidget().run()


@pytest.mark.parametrize(
    ("requested", "allowed", "runs"),
    [(False, True, False), (True, True, True), (True, False, False)],
)
def test_stability_check_is_optional(monkeypatch, requested, allowed, runs):
    import pycalphad

    from calphad_ipywidget.backends import pycalphad_backend

    calls = []
    monkeypatch.setattr(
        pycalphad_backend, "_check_stability", lambda *args: calls.append(args) or ["checked"]
    )
    widget = CalphadWidget(
        Path(pycalphad.__file__).parent / "tests" / "databases" / "pbsn.tdb",
        elements=["Pb", "Sn"],
        backend=pycalphad_backend.PycalphadBackend(check_stability=allowed),
    )
    assert widget.state["analysis"]["check_stability"] is False
    widget.set_one_axis(composition={"Sn": 40}, check_stability=requested)
    result = widget.run()
    assert bool(calls) is runs
    assert ("checked" in result.warnings) is runs
