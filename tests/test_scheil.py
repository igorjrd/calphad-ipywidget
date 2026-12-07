import itertools
import json
from pathlib import Path

import numpy as np
import pytest

from calphad_ipywidget import CalphadWidget, ScheilResult, ValidationError
from calphad_ipywidget.core.analysis import AnalysisDraft
from calphad_ipywidget.core.results import Equilibrium, PhaseState
from calphad_ipywidget.core.solidification import build_path

MASSES = (10.0, 30.0)


def state(phase, moles, x_b):
    return PhaseState(phase, moles, (1 - x_b, x_b), (1 - x_b) * 10 + x_b * 30)


def test_scheil_increments_accumulate_in_both_bases():
    steps = [
        Equilibrium(1000.0, (state("LIQUID", 1.0, 0.5),)),
        Equilibrium(990.0, (state("LIQUID", 0.6, 0.7), state("FCC", 0.4, 0.2))),
        Equilibrium(980.0, (state("FCC", 0.6, 0.7),)),
    ]
    path = build_path(steps, "LIQUID", MASSES, incremental=True)
    assert path.solid("mole") == pytest.approx([0, 0.4, 1])
    assert path.phase("FCC").mole == pytest.approx((0, 0.4, 1))
    # mass: alloy 20 g/mol; increments of 0.4 x 14 g and 0.6 x 24 g
    assert path.solid("mass") == pytest.approx([0, 0.28, 1])
    assert path.phase("LIQUID").x[1] == (0.5, 0.7, None)


def test_regions_follow_the_solids_that_are_forming():
    def step(temperature, *solids):
        states = [state("LIQUID", 0.5, 0.5)]
        states += [state(name, 0.1, 0.3) for name in solids]
        return Equilibrium(float(temperature), tuple(states))

    steps = [
        step(1000),
        step(999),
        step(998, "FCC"),
        step(997, "FCC"),
        step(996),  # nothing forms: stays in the same region
        step(995, "SI", "FCC"),
        step(994, "SI", "BETA"),
    ]
    path = build_path(steps, "LIQUID", MASSES, incremental=True)
    assert [(r.phases, r.start, r.end) for r in path.regions] == [
        (("LIQUID",), 0, 1),
        (("LIQUID", "FCC"), 1, 4),
        (("LIQUID", "FCC", "SI"), 4, 5),
        (("LIQUID", "SI", "BETA"), 5, 6),
    ]


def test_equilibrium_amounts_are_totals_and_gaps_get_names():
    steps = [
        Equilibrium(1000.0, (state("LIQUID", 1.0, 0.5),)),
        Equilibrium(990.0, (state("FCC", 0.5, 0.1), state("FCC", 0.5, 0.9))),
    ]
    path = build_path(steps, "LIQUID", MASSES, incremental=False)
    assert path.phase_names == ["LIQUID", "FCC", "FCC#2"]
    assert path.solid("mole") == pytest.approx([0, 1])
    assert path.solid("mass") == pytest.approx([0, 1])


def test_draft_builds_scheil_and_ignores_one_axis_fields():
    draft = AnalysisDraft(kind="scheil", start="999", stop="1")
    draft.sync_elements(["AL", "CU"])
    draft.update({"composition": {"CU": "4"}, "stop_liquid": "0,5"}, {})
    analysis, issues = draft.build(["AL", "CU"], ["FCC_A1", "LIQUID"])
    assert issues == []
    assert (analysis.kind, analysis.liquid_phase, analysis.stop_liquid) == (
        "scheil",
        "LIQUID",
        0.005,
    )
    analysis, issues = draft.build(["AL", "CU"], ["FCC_A1"])
    assert [i.field for i in issues] == ["liquid_phase"]
    draft.update({"scheil_step": "0"}, {})
    assert "scheil_step" in [i.field for i in draft.build(["AL", "CU"], ["LIQUID"])[1]]


@pytest.fixture(scope="module")
def pbsn():
    import pycalphad

    path = Path(pycalphad.__file__).parent / "tests" / "databases" / "pbsn.tdb"
    widget = CalphadWidget(path, elements=["Pb", "Sn"])
    widget.set_scheil(composition_unit="mole_fraction", balance="Pb", composition={"Sn": 0.5})
    widget.run()
    return widget


def test_pbsn_scheil_against_equilibrium(pbsn):
    result = pbsn.result
    assert isinstance(result, ScheilResult)
    scheil, equilibrium = result.scheil, result.equilibrium
    solid = np.array(scheil.solid())
    assert solid[0] == pytest.approx(0, abs=1e-6) and solid[-1] == pytest.approx(1, abs=1e-6)
    assert np.all(np.diff(solid) >= -1e-9)
    assert scheil.temperatures[0] == pytest.approx(result.liquidus)
    # liquidus ~ 215-220 C and eutectic ~ 181 C for Pb-Sn 50 mol %
    assert 480 < result.liquidus < 520
    assert scheil.temperatures[-1] == pytest.approx(454.5, abs=1.5)
    assert equilibrium.temperatures[-1] == pytest.approx(454.5, abs=1.5)
    # more liquid is left at the eutectic in Scheil, as the solid does not redistribute
    assert solid[-2] < equilibrium.solid()[-2]
    # conservation: the accumulated solid recomposes the alloy
    total = 0.0
    for series in scheil.phases[1:]:
        increments = np.diff(series.mole, prepend=0.0)
        total += np.sum(increments * np.array([v or 0.0 for v in series.x[1]]))
    assert total == pytest.approx(0.5, abs=2e-4)
    json.dumps(pbsn.result_data, allow_nan=False)


def test_scheil_exports_and_plots(pbsn):
    import matplotlib

    matplotlib.use("Agg")
    result = pbsn.result
    assert result.to_csv(temperature_unit="K").startswith("T_K,solid_mole,LIQUID,")
    assert result.table(phase="LIQUID", amount="mass")[0][2:] == ["w_PB", "w_SN"]
    regions = result.scheil.regions
    assert [r.phases[0] for r in regions] == ["LIQUID"] * len(regions)
    assert any(set(r.phases) == {"LIQUID", "BCT_A5", "FCC_A1"} for r in regions)  # eutectic
    assert regions[0].start == 0 and regions[-1].end == len(result.scheil.temperatures) - 1
    assert all(a.end == b.start for a, b in itertools.pairwise(regions))
    table = result.region_table()
    assert len(table) == len(regions) + 1 and table[-1][-1] == pytest.approx(1, abs=1e-6)
    axes = pbsn.plot()
    texts = [t.get_text() for t in axes.get_legend().get_texts()]
    assert texts[0] == "1. LIQUID" and texts[-1] == "Equilibrium"
    assert len(pbsn.plot(equilibrium=False).get_legend().get_texts()) == len(regions)
    assert len(pbsn.plot(view="phases").lines) == len(result.phase_names)
    assert len(pbsn.plot(phase="liquid", method="equilibrium").lines) == 2


def test_switching_analysis_marks_the_result_stale(pbsn):
    assert not pbsn.state["result_stale"]
    pbsn.set_one_axis()
    assert pbsn.state["result_stale"]
    pbsn.set_scheil()
    assert not pbsn.state["result_stale"]
    pbsn.set_scheil(compare_equilibrium=False)
    assert pbsn.state["result_stale"]
    assert pbsn.run().equilibrium is None


def test_scheil_needs_two_elements():
    import pycalphad

    path = Path(pycalphad.__file__).parent / "tests" / "databases" / "pbsn.tdb"
    with pytest.raises(ValidationError):
        CalphadWidget(path, elements=["Pb"]).set_scheil().run()
