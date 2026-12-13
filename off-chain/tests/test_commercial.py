import copy
import json

import pytest

from agroyield.commercial import (
    default_commercial_profile,
    simulate_commercial,
    validate_commercial_profile,
)
from agroyield.engine import DEFAULT_PARAMETERS, default_scenarios, simulate
from agroyield.server import _csv_report
from agroyield.store import AgroYieldStore


def test_default_commercial_profile_preserves_existing_scenario_results():
    parameters = default_scenarios(200)[0]["parameters"]
    profile = default_commercial_profile(parameters, "USD")

    legacy_result = simulate(parameters)
    commercial_result = simulate_commercial(parameters, profile, "USD")

    assert profile["lines"][0]["price_value"] == parameters["flour_price"]
    assert profile["lines"][0]["allocation_pct"] == parameters["flour_sales_pct"]
    assert commercial_result["commercial"]["total_revenue_ars"] == pytest.approx(
        legacy_result["commercial"]["total_revenue_ars"]
    )
    assert commercial_result["financial"]["ebitda_ars_year"] == pytest.approx(
        legacy_result["financial"]["ebitda_ars_year"]
    )
    assert commercial_result["financial"]["npv_ars"] == pytest.approx(
        legacy_result["financial"]["npv_ars"]
    )


def test_legacy_price_parameters_are_copied_as_per_kg_without_rewriting_them():
    parameters = copy.deepcopy(DEFAULT_PARAMETERS)
    parameters["flour_price_per_kg"] = parameters.pop("flour_price")
    parameters.pop("flour_price_unit")

    profile = default_commercial_profile(parameters, "USD")

    assert profile["lines"][0]["price_value"] == DEFAULT_PARAMETERS["flour_price"]
    assert profile["lines"][0]["price_unit"] == "kg"
    assert "flour_price_per_kg" in parameters
    assert "flour_price" not in parameters


def test_product_revenue_combines_distinct_market_channels_without_double_counting():
    parameters = copy.deepcopy(DEFAULT_PARAMETERS)
    parameters.update({"flour_sales_pct": 100, "seed_sales_pct": 0, "byproduct_sales_pct": 0})
    profile = default_commercial_profile(parameters, "USD")
    flour = profile["lines"][0]
    flour.update(
        {
            "allocation_pct": 60,
            "price_value": 829,
            "price_unit": "t",
            "market": "industrial",
        }
    )
    second_channel = copy.deepcopy(flour)
    second_channel.update(
        {
            "id": "second-channel",
            "quality": "fine_flour",
            "allocation_pct": 40,
            "price_value": 1.2,
            "price_unit": "kg",
            "market": "international_wholesale",
        }
    )
    profile["lines"].append(second_channel)

    result = simulate_commercial(parameters, profile, "USD")
    flour_kg = result["industrial"]["flour_kg"]

    assert result["commercial"]["products"]["flour"]["sold_kg"] == pytest.approx(flour_kg)
    assert result["commercial"]["products"]["flour"]["unsold_saleable_kg"] == pytest.approx(0)
    assert result["commercial"]["total_revenue_ars"] == pytest.approx(
        flour_kg * 0.6 * 0.829 + flour_kg * 0.4 * 1.2
    )
    assert len(result["commercial"]["market_trace"]) == 4


def test_commercial_profile_converts_foreign_quote_only_with_explicit_rate():
    parameters = copy.deepcopy(DEFAULT_PARAMETERS)
    parameters.update({"flour_sales_pct": 100, "seed_sales_pct": 0, "byproduct_sales_pct": 0})
    profile = default_commercial_profile(parameters, "USD")
    profile["lines"][0].update(
        {
            "price_value": 1000,
            "currency": "ARS",
            "fx_to_project": 0.001,
            "price_unit": "kg",
            "fx_date": "2026-12-13",
            "fx_source": "Referencia documentada del usuario",
        }
    )

    result = simulate_commercial(parameters, profile, "USD")

    assert result["commercial"]["total_revenue_ars"] == pytest.approx(
        result["industrial"]["flour_kg"]
    )
    assert result["commercial"]["market_trace"][0]["price_project_per_kg"] == pytest.approx(1)

    profile["lines"][0]["fx_to_project"] = None
    with pytest.raises(ValueError, match="tipo de cambio explícito"):
        validate_commercial_profile(profile, "USD")


def test_retail_price_is_a_reference_not_projected_revenue_by_default():
    parameters = copy.deepcopy(DEFAULT_PARAMETERS)
    parameters.update({"flour_sales_pct": 100, "seed_sales_pct": 0, "byproduct_sales_pct": 0})
    profile = default_commercial_profile(parameters, "USD")
    retail_line = profile["lines"][0]
    retail_line.update({"market": "ar_retail", "price_value": 100, "include_in_projection": False})

    result = simulate_commercial(parameters, profile, "USD")
    flour = result["commercial"]["products"]["flour"]

    assert flour["market_reference_kg"] == pytest.approx(flour["saleable_kg"])
    assert flour["sold_kg"] == 0
    assert result["commercial"]["total_revenue_ars"] == 0

    retail_line["include_in_projection"] = True
    included = simulate_commercial(parameters, profile, "USD")
    assert included["commercial"]["products"]["flour"]["sold_kg"] == pytest.approx(
        included["industrial"]["flour_kg"]
    )
    assert included["commercial"]["total_revenue_ars"] > 0


def test_state_does_not_rewrite_legacy_scenarios_until_profile_is_saved(tmp_path):
    path = tmp_path / "agroyield.json"
    store = AgroYieldStore(path)
    before = json.loads(path.read_text(encoding="utf-8"))
    scenario_before = copy.deepcopy(before["scenarios"][0])

    state = store.state()
    scenario = next(item for item in state["scenarios"] if item["id"] == scenario_before["id"])
    project = next(item for item in state["projects"] if item["id"] == scenario["project_id"])
    assert scenario["commercial_profile"]["lines"][0]["price_value"] == scenario_before["parameters"]["flour_price"]
    after_state = json.loads(path.read_text(encoding="utf-8"))
    stored_scenario = next(item for item in after_state["scenarios"] if item["id"] == scenario_before["id"])
    assert stored_scenario == scenario_before
    assert "commercial_profile" not in stored_scenario

    profile = scenario["commercial_profile"]
    profile["lines"][0].update({"market": "industrial", "allocation_pct": 100, "price_value": 829, "price_unit": "t"})
    store.update_scenario(scenario["id"], scenario["name"], scenario["parameters"], profile)
    run = store.run_scenario(scenario["id"])
    assert run["commercial_profile"]["lines"][0]["price_value"] == 829
    assert run["parameters"] == scenario["parameters"]
    assert "trazabilidad_canales_json" in _csv_report(scenario, project, profile)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda profile: profile["lines"][0].update({"allocation_pct": 101}), "entre 0 y 100"),
        (
            lambda profile: profile["dispositions"]["flour"].update(
                {"saleable_pct": 80, "autoconsumption_pct": 15, "inventory_pct": 10}
            ),
            "disposición total",
        ),
        (lambda profile: profile["lines"][0].update({"status": "verified"}), "fuente, fecha y enlace"),
        (lambda profile: profile["lines"][0].update({"quality": "organic_certified"}), "certificación verificable"),
    ],
)
def test_commercial_profile_rejects_unverifiable_or_overallocated_inputs(mutate, message):
    profile = default_commercial_profile(DEFAULT_PARAMETERS, "USD")
    mutate(profile)

    with pytest.raises(ValueError, match=message):
        validate_commercial_profile(profile, "USD")