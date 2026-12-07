import pytest

from calphad_ipywidget.core.analysis import AnalysisDraft

MASSES = {"FE": 55.847, "CR": 51.996, "NI": 58.69}


def draft_for(*elements, **fields):
    draft = AnalysisDraft(**fields)
    draft.sync_elements(sorted(elements))
    return draft


def test_balance_defaults_to_iron_and_is_not_an_input():
    draft = draft_for("CR", "FE", "NI")
    assert draft.balance == "FE"
    assert set(draft.composition) == {"CR", "NI"}


def test_build_converts_to_kelvin_and_fractions():
    draft = draft_for("CR", "FE", "NI")
    draft.update({"composition": {"cr": "18", "ni": "8,5"}}, MASSES)
    analysis, issues = draft.build(["CR", "FE", "NI"])
    assert issues == []
    assert analysis.composition == {"CR": 0.18, "NI": 0.085}
    assert analysis.composition_basis == "mass"
    assert analysis.axis.start == pytest.approx(573.15)
    assert analysis.axis.stop == pytest.approx(1873.15)
    assert analysis.axis.step == 10


@pytest.mark.parametrize(
    "patch, field",
    [
        ({"composition": {"CR": "0"}}, "composition.CR"),
        ({"composition": {"CR": "abc"}}, "composition.CR"),
        ({"composition": {"CR": "60", "NI": "50"}}, "composition"),
        ({"stop": "100"}, "stop"),
        ({"step": "0"}, "step"),
        ({"step": "5000"}, "step"),
        ({"start": "-300"}, "start"),
        ({"pressure": "nan"}, "pressure"),
    ],
)
def test_build_reports_the_offending_field(patch, field):
    draft = draft_for("CR", "FE", "NI")
    draft.update({"composition": {"CR": "18", "NI": "8"}}, MASSES)
    draft.update(patch, MASSES)
    analysis, issues = draft.build(["CR", "FE", "NI"])
    assert analysis is None
    assert field in {issue.field for issue in issues}


def test_temperature_unit_change_converts_limits_but_not_step():
    draft = draft_for("FE")
    draft.update({"temperature_unit": "K"}, MASSES)
    assert (draft.start, draft.stop, draft.step) == ("573.15", "1873.15", "10")


def test_mass_to_mole_conversion_roundtrips():
    draft = draft_for("CR", "FE", "NI")
    draft.update({"composition": {"CR": "18", "NI": "8"}}, MASSES)
    draft.update({"composition_unit": "mole_fraction"}, MASSES)
    moles = {"CR": 18 / 51.996, "NI": 8 / 58.69, "FE": 74 / 55.847}
    assert float(draft.composition["CR"]) == pytest.approx(
        moles["CR"] / sum(moles.values()), rel=1e-5
    )
    draft.update({"composition_unit": "mass_percent"}, MASSES)
    assert float(draft.composition["NI"]) == pytest.approx(8, rel=1e-4)


def test_basis_change_clears_what_cannot_be_converted():
    draft = draft_for("CR", "FE", "NI")
    draft.update({"composition": {"CR": "18"}}, MASSES)
    draft.update({"composition_unit": "mole_percent"}, MASSES)
    assert draft.composition == {"CR": "", "NI": ""}


def test_changing_balance_keeps_the_alloy():
    draft = draft_for("CR", "FE", "NI")
    draft.update({"composition": {"CR": "18", "NI": "8"}}, MASSES)
    draft.update({"balance": "NI"}, MASSES)
    assert draft.composition == {"CR": "18", "FE": "74"}
    assert draft.balance_value() == 8


def test_unknown_field_is_rejected():
    with pytest.raises(ValueError):
        draft_for("FE").update({"temperature": "1"}, MASSES)
