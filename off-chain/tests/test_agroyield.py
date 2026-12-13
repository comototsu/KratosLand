import copy
import csv
import io
import json
import threading
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from agroyield.commercial import default_commercial_profile, simulate_commercial
from agroyield.engine import (
    DEFAULT_PARAMETERS,
    FIELD_SCHEMA,
    SimulationValidationError,
    _irr,
    default_scenarios,
    sensitivity,
    simulate,
    validate_parameters,
)
from agroyield.server import make_handler
from agroyield.store import AgroYieldStore
from agroyield.planning import calculate_scenario, default_plan, validate_plan


def params():
    return copy.deepcopy(DEFAULT_PARAMETERS)


def test_demo_production_and_collection_formulas():
    result = simulate(params())

    assert result["production"]["estimated_trees"] == 100_000
    assert result["production"]["potential_production_kg"] == 850_000
    assert result["production"]["recoverable_before_collection_losses_kg"] == 680_000
    assert result["production"]["collection_losses_kg"] == 34_000
    assert result["production"]["collected_kg"] == 646_000
    assert result["production"]["daily_collection_tonnes"] == pytest.approx(646 / 90)
    assert result["production"]["manual_collection_kg"] + result["production"]["mechanized_collection_kg"] == pytest.approx(646_000)


def test_capacity_limits_processing_and_mass_balance_without_double_counting():
    result = simulate(params())
    industrial = result["industrial"]

    assert industrial["receiving_capacity_kg"] == 720_000
    assert industrial["available_processing_capacity_kg"] == 576_000
    assert industrial["processable_raw_kg"] == 576_000
    assert industrial["unprocessed_raw_kg"] == 70_000
    assert industrial["required_processing_capacity_t_per_hour"] == pytest.approx(646 / (8 * 90 * 0.8))
    assert industrial["seeds_kg"] == pytest.approx(52_992)
    assert industrial["flour_kg"] == pytest.approx(166_924.8)
    assert industrial["mass_balance_difference_kg"] == pytest.approx(0, abs=1e-8)
    assert industrial["plant_utilization_pct"] == pytest.approx(100)
    assert industrial["storage_shortfall_kg"] == 0


def test_collection_and_industrial_losses_are_sequential_and_zero_capacities_are_safe():
    parameters = params()
    parameters.update(
        {
            "collection_efficiency_pct": 50,
            "collection_loss_pct": 20,
            "receiving_capacity_t_per_day": 0,
            "processing_capacity_t_per_hour": 0,
            "machine_availability_pct": 0,
        }
    )
    result = simulate(parameters)

    assert result["production"]["recoverable_before_collection_losses_kg"] == 425_000
    assert result["production"]["collection_losses_kg"] == 85_000
    assert result["production"]["collected_kg"] == 340_000
    assert result["industrial"]["processable_raw_kg"] == 0
    assert result["industrial"]["plant_utilization_pct"] is None
    assert result["industrial"]["required_processing_capacity_t_per_hour"] is None
    assert result["industrial"]["bottlenecks"] == ["recepción", "procesamiento", "almacenamiento"]
    assert result["industrial"]["storage_shortfall_kg"] == 190_000


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("area_ha", -1, "Superficie"),
        ("collection_efficiency_pct", 101, "Eficiencia"),
        ("evaluation_years", 1.5, "entero"),
        ("hours_per_day", float("nan"), "finito"),
    ],
)
def test_rejects_invalid_values(key, value, message):
    parameters = params()
    parameters[key] = value
    with pytest.raises(SimulationValidationError, match=message):
        validate_parameters(parameters)


def test_rejects_missing_unknown_and_non_complementary_collection_shares():
    parameters = params()
    with pytest.raises(SimulationValidationError, match="Faltan parámetros"):
        validate_parameters({key: value for key, value in parameters.items() if key != "area_ha"})
    parameters["unexpected"] = 1
    with pytest.raises(SimulationValidationError, match="desconocidos"):
        validate_parameters(parameters)


def test_rejects_unsupported_price_unit():
    parameters = params()
    parameters["flour_price_unit"] = "kg/1000"

    with pytest.raises(SimulationValidationError, match="unidad del precio"):
        validate_parameters(parameters)
    parameters = params()
    parameters["manual_collection_pct"] = 60
    with pytest.raises(SimulationValidationError, match="deben sumar 100%"):
        validate_parameters(parameters)
    parameters = params()
    parameters["manual_collection_pct"] = 60.005
    parameters["mechanized_collection_pct"] = 39.99
    with pytest.raises(SimulationValidationError, match="deben sumar 100%"):
        validate_parameters(parameters)


def test_revenue_operating_costs_npv_irr_and_payback():
    parameters = params()
    parameters.update(
        {
            "capex_ars": 100,
            "working_capital_ars": 0,
            "discount_rate_pct": 0,
            "evaluation_years": 1,
            "external_financing_pct": 25,
            "personnel_cost_ars_year": 0,
            "energy_cost_ars_year": 0,
            "fuel_cost_ars_year": 0,
            "maintenance_cost_ars_year": 0,
            "transport_cost_ars_year": 0,
            "inputs_cost_ars_year": 0,
            "other_cost_ars_year": 0,
            "harvest_cost_ars_per_kg": 0,
            "commercial_cost_pct": 0,
        }
    )
    result = simulate(parameters)
    finance = result["financial"]
    revenue = result["commercial"]["total_revenue_ars"]

    assert revenue == pytest.approx(
        result["commercial"]["flour_revenue_ars"]
        + result["commercial"]["seeds_revenue_ars"]
        + result["commercial"]["byproducts_revenue_ars"]
    )
    assert finance["operating_costs_ars_year"] == 0
    assert finance["ebitda_ars_year"] == pytest.approx(revenue)
    assert finance["npv_ars"] == pytest.approx(revenue - 100)
    assert finance["irr_pct"] == pytest.approx((revenue / 100 - 1) * 100)
    assert finance["payback_years"] == pytest.approx(100 / revenue)
    assert finance["external_funding_need_ars"] == 25
    assert finance["equity_funding_need_ars"] == 75
    assert _irr(100, 100, 1) == pytest.approx(0)
    assert _irr(100, 50, 1) == pytest.approx(-50)


def test_price_units_are_explicit_and_convert_usd_per_tonne_once():
    parameters = params()
    parameters.update(
        {
            "flour_yield_pct": 125_200 / (576_000 * 0.92 * 0.9) * 100,
            "flour_sales_pct": 100,
            "seed_sales_pct": 0,
            "byproduct_sales_pct": 0,
            "flour_price": 829,
            "flour_price_unit": "t",
        }
    )

    per_tonne = simulate(parameters)
    assert per_tonne["industrial"]["flour_kg"] == pytest.approx(125_200)
    assert per_tonne["commercial"]["revenue_breakdown"][0]["revenue"] == pytest.approx(103_790.8)
    assert per_tonne["commercial"]["revenue_breakdown"][0]["price_unit"] == "t"

    parameters["flour_price_unit"] = "kg"
    per_kg = simulate(parameters)
    assert per_kg["industrial"]["flour_kg"] == pytest.approx(125_200)
    assert per_kg["commercial"]["revenue_breakdown"][0]["revenue"] == pytest.approx(103_790_800)
    assert per_kg["commercial"]["revenue_breakdown"][0]["price_unit"] == "kg"


def test_legacy_price_parameter_is_preserved_as_per_kg():
    parameters = params()
    parameters.pop("flour_price")
    parameters["flour_price_per_kg"] = 829
    result = simulate(parameters)

    flour = result["commercial"]["revenue_breakdown"][0]
    assert flour["price_value"] == 829
    assert flour["price_unit"] == "kg"


def test_default_scenarios_preserve_per_kg_price_semantics():
    conservative, base, optimistic = default_scenarios()

    assert conservative["parameters"]["flour_price_unit"] == "kg"
    assert base["parameters"]["flour_price_unit"] == "kg"
    assert optimistic["parameters"]["flour_price_unit"] == "kg"


def test_cash_flow_table_reconciles_ebitda_and_npv():
    result = simulate(params())
    financial = result["financial"]
    rows = financial["cash_flow_table"]
    fixed_costs = sum(financial["fixed_cost_components_ars_year"].values())
    costs = financial["cost_components_ars_year"]
    revenue = result["commercial"]["total_revenue_ars"]

    assert fixed_costs == pytest.approx(financial["fixed_operating_costs_ars_year"])
    assert costs["harvest"] == pytest.approx(result["production"]["collected_kg"] * result["parameters"]["harvest_cost_ars_per_kg"])
    assert costs["commercial"] == pytest.approx(revenue * result["parameters"]["commercial_cost_pct"] / 100)
    assert sum(costs.values()) == pytest.approx(financial["operating_costs_ars_year"])
    assert financial["ebitda_ars_year"] == pytest.approx(revenue - sum(costs.values()))
    assert rows[0]["initial_investment"] == pytest.approx(params()["capex_ars"])
    assert rows[0]["working_capital_change"] == pytest.approx(params()["working_capital_ars"])
    assert rows[0]["net_cash_flow"] == pytest.approx(-financial["total_investment_ars"])
    assert all(row["taxes"] == 0 for row in rows)
    assert rows[1]["net_cash_flow"] == pytest.approx(financial["ebitda_ars_year"])
    assert sum(row["present_value"] for row in rows) == pytest.approx(financial["npv_ars"])


def test_financial_input_units_use_project_currency_and_period():
    monetary_fields = [field for field in FIELD_SCHEMA if field["section"] == "Finanzas"]

    assert monetary_fields
    assert all("ARS" not in field["unit"] for field in monetary_fields)
    assert next(field for field in monetary_fields if field["key"] == "other_cost_ars_year")["unit"] == "moneda del proyecto/año"


def test_harvest_cost_sensitivity_changes_costs_not_production_or_sales():
    base = simulate(params())
    parameters = params()
    parameters["harvest_cost_ars_per_kg"] += 10
    updated = simulate(parameters)

    assert updated["production"] == base["production"]
    assert updated["commercial"] == base["commercial"]
    assert updated["financial"]["operating_costs_ars_year"] - base["financial"]["operating_costs_ars_year"] == pytest.approx(646_000 * 10)


def test_sensitivity_returns_independent_valid_cases():
    rows = sensitivity(params())

    assert [row["case"] for row in rows] == [
        "Actual",
        "Producción por árbol −20%",
        "Producción por árbol +20%",
        "Costo de recolección +20%",
        "Precio harina −15%",
        "Precio harina +15%",
        "Disponibilidad de planta 60%",
        "Mecanización +20 puntos",
        "Logística +20%",
    ]
    assert rows[1]["production_kg"] == pytest.approx(rows[0]["production_kg"] * 0.8)
    assert rows[3]["collected_tonnes"] == pytest.approx(rows[0]["collected_tonnes"])
    assert rows[-1]["cost_breakdown"]["transport"] == pytest.approx(
        rows[0]["cost_breakdown"]["transport"] * 1.2
    )
    assert len(default_scenarios()) == 3


def test_sensitivity_exposes_inputs_and_collection_cost_scope():
    parameters = params()
    parameters.update(
        {
            "yield_per_tree_kg_year": 6.8,
            "collection_efficiency_pct": 70,
            "machine_availability_pct": 60,
        }
    )

    rows = sensitivity(parameters)
    actual = rows[0]
    more_mechanized = next(row for row in rows if row["case"] == "Mecanización +20 puntos")

    assert not any(row["case"] == "Disponibilidad de planta 60%" for row in rows)
    assert more_mechanized["applied_parameters"]["manual_collection_pct"] == 45
    assert more_mechanized["applied_parameters"]["mechanized_collection_pct"] == 55
    assert more_mechanized["production_detail"]["manual_collection_tonnes"] == pytest.approx(452.2 * 0.45)
    assert more_mechanized["production_detail"]["mechanized_collection_tonnes"] == pytest.approx(452.2 * 0.55)
    assert more_mechanized["cost_breakdown"] == actual["cost_breakdown"]
    assert more_mechanized["mechanization_economics_modelled"] is False


def test_availability_sensitivity_reduces_processed_volume_when_it_is_a_bottleneck():
    parameters = params()
    parameters.update(
        {
            "yield_per_tree_kg_year": 6.8,
            "collection_efficiency_pct": 70,
            "machine_availability_pct": 80,
        }
    )

    rows = sensitivity(parameters)

    assert rows[0]["production_detail"]["processable_tonnes"] == pytest.approx(452.2)
    reduced_availability = next(row for row in rows if row["case"] == "Disponibilidad de planta 60%")
    assert reduced_availability["production_detail"]["processable_tonnes"] == pytest.approx(432)
    assert reduced_availability["flour_kg"] < rows[0]["flour_kg"]


def test_conservative_financial_anomaly_reconstructs_without_adjusting_inputs():
    parameters = params()
    parameters.update(
        {
            "yield_per_tree_kg_year": 6.8,
            "collection_efficiency_pct": 70,
            "machine_availability_pct": 60,
            "flour_price": 1020,
            "flour_price_unit": "t",
            "seed_price": 500,
            "seed_price_unit": "t",
            "byproduct_price": 120,
            "byproduct_price_unit": "t",
            "capex_ars": 120_000_000,
            "working_capital_ars": 25_000_000,
            "personnel_cost_ars_year": 22_000_000,
            "energy_cost_ars_year": 7_000_000,
            "fuel_cost_ars_year": 6_000_000,
            "maintenance_cost_ars_year": 5_000_000,
            "transport_cost_ars_year": 4_000_000,
            "inputs_cost_ars_year": 3_000_000,
            "other_cost_ars_year": 2_000_000,
            "harvest_cost_ars_per_kg": 45,
        }
    )
    profile = default_commercial_profile(parameters, "USD")
    prices = {"flour": (1020, "t"), "seeds": (500, "t"), "byproducts": (120, "t")}
    for line in profile["lines"]:
        line["price_value"], line["price_unit"] = prices[line["product_key"]]
    original_parameters = copy.deepcopy(parameters)
    result = simulate_commercial(parameters, profile, "USD")
    lower_production = copy.deepcopy(parameters)
    lower_production["yield_per_tree_kg_year"] *= 0.8
    lower_result = simulate_commercial(lower_production, profile, "USD")
    live_sensitivity = sensitivity(result["parameters"])[0]

    assert parameters == original_parameters
    assert result["production"]["collected_kg"] == pytest.approx(452_200)
    assert result["industrial"]["processable_raw_kg"] == pytest.approx(432_000)
    assert result["industrial"]["unprocessed_raw_kg"] == pytest.approx(20_200)
    assert result["industrial"]["storage_shortfall_kg"] == 0
    assert result["industrial"]["flour_kg"] == pytest.approx(125_193.6)
    assert result["industrial"]["seeds_kg"] == pytest.approx(39_744)
    assert result["industrial"]["byproducts_kg"] == pytest.approx(93_000.96)
    assert result["industrial"]["mass_balance_difference_kg"] == pytest.approx(0, abs=1e-8)
    assert result["financial"]["fixed_operating_costs_ars_year"] == pytest.approx(49_000_000)
    assert result["financial"]["harvest_cost_ars_year"] == pytest.approx(20_349_000)
    assert result["commercial"]["total_revenue_ars"] == pytest.approx(103_788.27648)
    assert result["commercial"]["products"]["flour"]["sold_kg"] == pytest.approx(87_635.52)
    assert result["commercial"]["market_trace"][0]["price_per_kg_normalized"] == pytest.approx(1.02)
    assert live_sensitivity["revenue_ars"] == pytest.approx(result["commercial"]["total_revenue_ars"])
    assert live_sensitivity["ebitda_ars"] == pytest.approx(result["financial"]["ebitda_ars_year"])
    assert result["financial"]["ebitda_ars_year"] == pytest.approx(-69_250_401.137344)
    assert result["financial"]["npv_ars"] == pytest.approx(-435_330_373.6815082)
    assert result["financial"]["irr_pct"] is None
    assert result["financial"]["cash_flow_table"][0]["net_cash_flow"] == pytest.approx(-145_000_000)
    assert result["financial"]["cash_flow_table"][-1]["residual_value"] == 0
    assert result["financial"]["cash_flow_table"][-1]["working_capital_change"] == 0
    assert lower_result["commercial"]["total_revenue_ars"] == pytest.approx(86_913.0715264)
    assert lower_result["financial"]["harvest_cost_ars_year"] == pytest.approx(16_279_200)
    assert lower_result["financial"]["ebitda_ars_year"] == pytest.approx(-65_196_632.58204992)


def test_natural_forest_planning_defaults_do_not_assume_tree_density_or_quotes():
    plan = validate_plan(default_plan())
    result = calculate_scenario(plan, "base")

    assert plan["forest"]["total_surface_ha"] == 200
    assert plan["forest"]["sectors"][0]["adult_tree_count"] is None
    assert plan["forest"]["sectors"][0]["usable_surface_ha"] is None
    assert [item["annual_production_t"] for item in plan["scenarios"]] == [280, 340, 400]
    assert plan["scenarios"][1]["processing_capacity_kg_h"] == 750
    assert plan["scenarios"][1]["expanded_capacity_kg_h"] == 1500
    assert result["forest"]["production_reference_t"] == 340
    assert result["forest"]["usable_surface_ha"] is None
    assert result["forest"]["adult_tree_count"] is None
    assert result["industrial"]["plant_utilization_pct"] is not None
    assert result["budget"]["unpriced_machinery_count"] > 0
    assert result["budget"]["total_funding_target_usd"] == 0
    assert result["funding"]["units_needed"] == 0
    assert result["budget"]["completeness"] == "incompleto"
    assert result["budget"]["facility_area_m2"]["covered"] == pytest.approx(680)
    assert result["industrial"]["product_storage"]["raw"]["capacity_t"] == 50
    assert result["industrial"]["product_storage"]["flour"]["capacity_t"] == 15
    assert result["industrial"]["product_storage"]["seeds"]["capacity_t"] == pytest.approx(7.5)
    assert result["industrial"]["nominal_capacity_t"] == pytest.approx(540)
    assert result["industrial"]["effective_capacity_t"] == pytest.approx(432)
    assert result["parametric_finance"]["opex_usd_year"] is None
    assert result["parametric_finance"]["capex_usd"] is None
    assert result["parametric_finance"]["ebitda_usd_year"] is None
    assert result["parametric_finance"]["npv_usd"] is None
    assert result["parametric_finance"]["funding_target_usd"] is None


def test_parametric_cost_inputs_are_independent_across_production_scenarios():
    plan = validate_plan(default_plan())
    conservative, base, optimistic = [scenario["economic_inputs"] for scenario in plan["scenarios"]]
    conservative["personnel"][0]["quantity"] = 0
    conservative["energy"]["reviewed"] = True

    assert base["personnel"][0]["quantity"] is None
    assert optimistic["personnel"][0]["quantity"] is None
    assert base["energy"]["reviewed"] is False
    assert optimistic["energy"]["reviewed"] is False


def test_forest_report_separates_potential_harvest_transport_plant_entry_and_processing():
    plan = default_plan()
    result = calculate_scenario(plan, "base")
    forest = result["forest"]
    industrial = result["industrial"]

    assert forest["biological_potential_t"] == pytest.approx(340)
    assert forest["production_available_t"] == pytest.approx(forest["recoverable_t"])
    assert forest["harvested_t"] == pytest.approx(forest["recoverable_t"] - forest["collection_losses_t"])
    assert forest["transported_t"] == pytest.approx(forest["collected_t"])
    assert forest["plant_inlet_t"] == pytest.approx(forest["transported_t"])
    assert industrial["processed_t"] <= forest["plant_inlet_t"]


def test_process_capacity_uses_the_bottleneck_stage_and_expansion_comparison():
    plan = default_plan()
    base = plan["scenarios"][1]
    base["process_stage_capacity_kg_h"]["milling"] = 100

    result = calculate_scenario(plan, "base")
    industrial = result["industrial"]
    milling = next(stage for stage in industrial["process_stages"] if stage["id"] == "milling")
    expected_limit = 100 * 90 * 8 * 0.8 / 1000 / (1 - base["industrial_loss_pct"] / 100)

    assert industrial["effective_capacity_t"] == pytest.approx(expected_limit)
    assert industrial["processed_t"] == pytest.approx(expected_limit)
    assert milling["capacity_kg_h"] == 100
    assert milling["capacity_utilization_pct"] == pytest.approx(100)
    assert "Molienda" in industrial["capacity_bottlenecks"]
    assert industrial["expansion_capacity_t"] == pytest.approx(industrial["effective_capacity_t"])

    unbounded_plan = default_plan()
    unbounded = calculate_scenario(unbounded_plan, "base")["industrial"]
    assert unbounded["expansion_capacity_t"] > unbounded["effective_capacity_t"]


def test_selected_equipment_is_not_summed_across_a_serial_stage_or_unselected_harvest_options():
    plan = default_plan()
    receiving_machines = [machine for machine in plan["machinery"] if machine["process_stage"] == "receiving"]
    receiving_machines[0].update({"capacity_kg_h": 500, "quantity": 1, "include_in_capacity": "Sí"})
    receiving_machines[1].update({"capacity_kg_h": 300, "quantity": 1, "include_in_capacity": "Sí"})
    harvester = next(machine for machine in plan["machinery"] if machine["budget_area"] == "harvesting_machinery")
    harvester.update({"capacity_kg_h": 10, "quantity": 2, "include_in_collection_capacity": "Sí"})

    result = calculate_scenario(plan, "base")
    receiving = result["industrial"]["process_stages"][0]

    assert receiving["capacity_kg_h"] == 300
    assert result["industrial"]["effective_capacity_t"] == pytest.approx(300 * 90 * 8 * 0.8 / 1000)
    assert result["forest"]["collection_capacity_known_kg_h"] == 20


def test_facility_machine_area_services_and_payroll_roll_into_budget_once():
    plan = default_plan()
    for area in plan["budget"]:
        area.update({"capex_usd": 0, "opex_usd_year": 0, "working_capital_usd": 0})
    for machine in plan["machinery"]:
        machine["quantity"] = 0

    mill = next(machine for machine in plan["machinery"] if machine["facility_id"] == "milling")
    mill.update({"quantity": 2, "installation_area_m2": 10, "status": "Seleccionado"})
    milling_facility = next(facility for facility in plan["facilities"] if facility["id"] == "milling")
    milling_facility["construction_alternatives"][0]["costs_usd"]["structure"] = 1000
    plan["site_services"][0].update({"capex_usd": 300, "opex_usd_year": 500})
    role = plan["workforce"][0]
    role.update({"quantity": 2, "monthly_salary_usd": 1000, "social_charges_pct": 30, "months_per_year": 3})

    result = calculate_scenario(plan, "base")
    budget = result["budget"]
    mill_output = next(item for item in budget["facilities"] if item["id"] == "milling")

    assert mill_output["equipment_area_required_m2"] == 20
    assert budget["facility_capex_usd"] == 1000
    assert budget["site_services_capex_usd"] == 300
    assert budget["payroll_opex_usd_year"] == 7800
    assert budget["site_services_opex_usd_year"] == 500
    assert budget["capex_usd"] == 1300
    assert budget["opex_usd_year"] == 8300
    assert budget["total_funding_target_usd"] == 9600


def test_building_alternatives_compare_but_only_active_choice_rolls_into_capex():
    plan = default_plan()
    for area in plan["budget"]:
        area.update({"capex_usd": 0, "opex_usd_year": 0, "working_capital_usd": 0})
    facility = next(item for item in plan["facilities"] if item["id"] == "milling")
    base = facility["construction_alternatives"][0]
    base["costs_usd"]["structure"] = 1000
    alternative = copy.deepcopy(base)
    alternative.update({"id": "steel-frame", "name": "Estructura metálica", "method": "Pórticos metálicos"})
    alternative["costs_usd"]["structure"] = 700
    facility["construction_alternatives"].append(alternative)

    first_result = calculate_scenario(plan, "base")
    facility["active_construction_alternative_id"] = "steel-frame"
    second_result = calculate_scenario(plan, "base")

    assert first_result["budget"]["facility_capex_usd"] == 1000
    assert second_result["budget"]["facility_capex_usd"] == 700
    assert second_result["budget"]["total_funding_target_usd"] == 700


def test_forest_processing_balance_and_funding_units_recalculate_from_inputs():
    plan = default_plan()
    base = plan["scenarios"][1]
    base.update({"initial_moisture_pct": 10, "target_moisture_pct": 5})
    plan["budget"][0]["capex_usd"] = 1000
    plan["budget"][0]["opex_usd_year"] = 500
    plan["budget"][0]["working_capital_usd"] = 250
    plan["funding"]["opening_balance_usd"] = 500
    plan["budget"][0]["executed_usd"] = 100

    result = calculate_scenario(plan, "base")
    industrial = result["industrial"]
    budget = result["budget"]

    assert industrial["processed_t"] == pytest.approx(result["forest"]["collected_t"])
    assert industrial["moisture_removed_t"] > 0
    assert industrial["mass_balance_difference_t"] == pytest.approx(0, abs=1e-8)
    assert budget["total_funding_target_usd"] == pytest.approx(1750)
    assert result["funding"]["units_needed"] == 350
    assert result["funding"]["funded_pct"] == pytest.approx(500 / 1750 * 100)
    assert result["funding"]["available_balance_usd"] == pytest.approx(400)


def test_integral_and_pulp_flour_lines_are_separate_and_conserve_mass():
    plan = default_plan()
    scenario = plan["scenarios"][1]
    scenario.update({
        "integral_line_pct": 40,
        "pulp_seed_line_pct": 60,
        "integral_flour_yield_pct": 80,
        "pulp_flour_yield_pct": 50,
        "integral_flour_sales_pct": 100,
        "integral_flour_price_usd_kg": 2,
        "pulp_flour_sales_pct": 100,
        "pulp_flour_price_usd_kg": 3,
    })

    result = calculate_scenario(plan, "base")
    industrial = result["industrial"]
    commercial = result["commercial"]
    integral = industrial["output_mass_t"] * 0.4 * 0.8
    pulp_input = industrial["output_mass_t"] * 0.6
    pulp_flour = (pulp_input - pulp_input * 0.1) * 0.5

    assert industrial["integral_flour_t"] == pytest.approx(integral)
    assert industrial["pulp_flour_t"] == pytest.approx(pulp_flour)
    assert industrial["flour_t"] == pytest.approx(integral + pulp_flour)
    assert industrial["mass_balance_difference_t"] == pytest.approx(0, abs=1e-8)
    assert commercial["products"]["integral_flour"]["revenue_usd"] == pytest.approx(integral * 1000 * 2)
    assert commercial["products"]["pulp_flour"]["revenue_usd"] == pytest.approx(pulp_flour * 1000 * 3)


def test_funding_contributions_count_only_received_whole_units_at_current_unit_price():
    plan = default_plan()
    plan["budget"][0]["capex_usd"] = 100
    plan["funding"]["contributions"] = [
        {"id": "received-1", "participant_ref": "alias-01", "units": 3, "unit_price_usd": 5, "status": "Recibido", "date": "2026-01-02", "reference": "local-ref"},
        {"id": "pledged-1", "participant_ref": "alias-02", "units": 4, "status": "Comprometido", "date": "2026-01-03", "reference": ""},
        {"id": "cancelled-1", "participant_ref": "alias-03", "units": 5, "status": "Cancelado", "date": "2026-01-04", "reference": ""},
    ]

    plan["funding"]["unit_price_usd"] = 10
    result = calculate_scenario(plan, "base")

    assert result["funding"]["raised_usd"] == 15
    assert result["funding"]["contribution_units_received"] == 3
    assert result["funding"]["contribution_units_committed"] == 4
    assert result["funding"]["units_needed"] == 10


def test_executed_expense_records_roll_up_with_receipt_and_imported_balance():
    plan = default_plan()
    area = plan["budget"][1]
    area["capex_usd"] = 1000
    area["executed_usd"] = 100
    area["expenses"] = [{
        "id": "expense-1", "description": "Relevamiento de parcelas", "amount_usd": 25.5,
        "date": "2026-03-01", "receipt_url": "https://example.invalid/receipt", "reference": "FAC-001",
    }]

    result = calculate_scenario(plan, "base")
    area_result = next(item for item in result["budget"]["budget_areas"] if item["id"] == area["id"])

    assert area_result["executed_usd"] == pytest.approx(125.5)
    assert area_result["expenses"][0]["receipt_url"] == "https://example.invalid/receipt"
    assert result["funding"]["spent_usd"] == pytest.approx(125.5)
    assert result["funding"]["available_balance_usd"] == pytest.approx(-125.5)


def test_tree_density_is_calculated_per_sector_only_from_measured_counts():
    plan = default_plan()
    sector = plan["forest"]["sectors"][0]
    sector.update({"adult_tree_count": 2400, "usable_surface_ha": 80, "production_per_tree_kg_year": 8.5})

    result = calculate_scenario(plan, "base")
    measured = result["forest"]["sectors"][0]

    assert measured["density_trees_per_ha"] == 12
    assert measured["tree_based_production_t"] == pytest.approx(20.4)
    assert result["forest"]["usable_surface_ha"] == 80


def test_machine_quotes_are_individual_and_quote_total_is_used_only_after_entry():
    plan = default_plan()
    machine = next(item for item in plan["machinery"] if item["code"] == "HAR-SWEEPER")
    machine.update({"acquisition_mode": "Compra", "unit_price_usd": 1000, "transport_usd": 100, "actual_paid_usd": 25})
    machine["quotes"].append({
        "id": "quote-1", "provider": "Proveedor ingresado por usuario", "country": "AR", "url": "https://example.invalid/equipo",
        "status": "Cotizado", "acquisition_mode": "Compra", "price_usd": 900, "transport_usd": 50,
        "import_usd": None, "installation_usd": None, "commissioning_usd": None, "annual_maintenance_usd": None,
        "capacity_kg_h": 300, "power_kw": 4, "useful_life_years": 5, "date": "2026-01-01", "notes": "Cotización de prueba",
    })

    result = calculate_scenario(validate_plan(plan), "base")
    machine_result = next(item for item in result["budget"]["machinery"] if item["id"] == machine["id"])

    assert machine_result["capex_usd"] == 1100
    assert machine_result["actual_paid_usd"] == 25
    assert result["budget"]["machinery_capex_usd"] == 1100
    assert result["funding"]["spent_usd"] == 25


@pytest.mark.parametrize(
    ("mode", "cost_field", "expected_opex"),
    [("Alquiler", "annual_lease_usd", 900), ("Servicio contratado", "service_usd_per_t", 900)],
)
def test_non_purchase_machine_acquisition_costs_are_included_in_opex(mode, cost_field, expected_opex):
    plan = default_plan()
    machine = plan["machinery"][0]
    machine.update({"quantity": 1, "acquisition_mode": mode, cost_field: 900})

    result = calculate_scenario(plan, "base")

    assert result["budget"]["opex_usd_year"] == pytest.approx(expected_opex if mode == "Alquiler" else 900 * result["forest"]["collected_t"])


def test_contracted_service_opex_scales_by_quantity():
    plan = default_plan()
    machine = plan["machinery"][0]
    machine.update({"quantity": 3, "acquisition_mode": "Servicio contratado", "service_usd_per_t": 12})

    result = calculate_scenario(plan, "base")

    assert result["budget"]["opex_usd_year"] == pytest.approx(3 * 12 * result["forest"]["collected_t"])


def test_total_revenue_is_pending_when_any_sold_product_has_no_price():
    plan = default_plan()
    base = plan["scenarios"][1]
    base.update({
        "integral_line_pct": 50,
        "pulp_seed_line_pct": 50,
        "integral_flour_sales_pct": 100,
        "pulp_flour_sales_pct": 100,
        "integral_flour_price_usd_kg": 2,
        "pulp_flour_price_usd_kg": None,
    })

    result = calculate_scenario(plan, "base")

    assert result["commercial"]["products"]["integral_flour"]["revenue_usd"] > 0
    assert result["commercial"]["products"]["pulp_flour"]["sold_t"] > 0
    assert result["commercial"]["products"]["pulp_flour"]["revenue_usd"] is None
    assert result["commercial"]["known_revenue_usd"] > 0
    assert result["commercial"]["total_revenue_usd"] is None
    assert result["budget"]["operating_result_usd_year"] is None


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda plan: plan["forest"]["sectors"][0].update({"usable_surface_ha": 201}), "no puede superar"),
        (lambda plan: plan["scenarios"][1].update({"target_moisture_pct": 10, "initial_moisture_pct": 5}), "no puede superar"),
        (lambda plan: plan["funding"].update({"unit_price_usd": 0}), "Precio por unidad"),
        (lambda plan: plan["scenarios"][1].update({"integral_line_pct": 30, "pulp_seed_line_pct": 50}), "debe sumar 100%"),
        (lambda plan: plan["budget"][0].update({"expenses": [{"id": "bad", "description": "sin importe", "amount_usd": -1}]}), "Importe del gasto"),
    ],
)
def test_forest_planning_rejects_invalid_area_moisture_and_funding(mutate, message):
    plan = default_plan()
    mutate(plan)
    with pytest.raises(ValueError, match=message):
        validate_plan(plan)


def project_payload(name="Proyecto de prueba"):
    return {
        "name": name,
        "description": "Descripción",
        "location": "Catamarca, Argentina",
        "area_ha": 40,
        "exploitation_type": "Cultivo",
        "activity": "Producción y procesamiento",
        "currency": "USD",
        "campaign_reference": "",
    }


def test_store_migrates_legacy_data_without_dropping_saved_runs(tmp_path):
    data_file = tmp_path / "existing.json"
    original = AgroYieldStore(data_file)
    scenario = original.state()["scenarios"][0]
    original.run_scenario(scenario["id"])
    old_state = original.state()
    old_state.pop("plans")
    saved_run_id = old_state["runs"][0]["id"]
    data_file.write_text(json.dumps(old_state), encoding="utf-8")

    migrated = AgroYieldStore(data_file).state()

    assert len(migrated["plans"]) == len(migrated["projects"])
    assert migrated["plans"][0]["data"]["forest"]["total_surface_ha"] == migrated["projects"][0]["area_ha"]
    assert migrated["runs"][0]["id"] == saved_run_id
    assert len(migrated["scenarios"]) == 3


def test_http_state_migrates_legacy_agrofi_scenarios(tmp_path):
    data_file = tmp_path / "legacy-plan.json"
    original = AgroYieldStore(data_file)
    old_state = original.state()
    plan_record = old_state["plans"][0]
    plan_record.pop("results")
    legacy_facility = next(item for item in plan_record["data"]["facilities"] if item["id"] == "milling")
    legacy_facility.pop("construction_alternatives")
    legacy_facility.pop("active_construction_alternative_id")
    legacy_facility["costs_usd"]["structure"] = 56
    for scenario in plan_record["data"]["scenarios"]:
        scenario["flour_yield_pct"] = 37
        scenario["flour_sales_pct"] = 65
        scenario["flour_price_usd_kg"] = 4.25
        for key in (
            "integral_line_pct",
            "pulp_seed_line_pct",
            "integral_flour_yield_pct",
            "pulp_flour_yield_pct",
            "integral_flour_sales_pct",
            "pulp_flour_sales_pct",
            "integral_flour_price_usd_kg",
            "pulp_flour_price_usd_kg",
        ):
            scenario.pop(key)
    legacy_machine = copy.deepcopy(plan_record["data"]["machinery"][0])
    legacy_machine["id"] = "custom-legacy-machine"
    for key in (
        "process_stage",
        "include_in_capacity",
        "include_in_collection_capacity",
        "facility_id",
        "installation_area_m2",
        "dimensions",
        "weight_kg",
        "construction_material",
        "installation_requirements",
        "complementary_equipment",
        "power_supply",
        "energy_kwh_t",
    ):
        legacy_machine.pop(key)
    plan_record["data"]["machinery"].append(legacy_machine)
    old_state["plans"][0]["data"]["scenarios"][1]["industrial_loss_pct"] = 12
    data_file.write_text(json.dumps(old_state), encoding="utf-8")

    store = AgroYieldStore(data_file)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/api/state"
        with urlopen(url, timeout=3) as response:
            state = json.loads(response.read())
        migrated = state["plans"][0]["data"]["scenarios"][1]
        assert migrated["integral_flour_yield_pct"] == 37
        assert migrated["pulp_flour_yield_pct"] == 37
        assert migrated["integral_flour_sales_pct"] == 65
        assert migrated["pulp_flour_sales_pct"] == 65
        assert migrated["integral_flour_price_usd_kg"] == 4.25
        assert migrated["pulp_flour_price_usd_kg"] == 4.25
        assert migrated["industrial_loss_pct"] == 12
        assert state["plans"][0]["results"]
        migrated_machine = next(machine for machine in state["plans"][0]["data"]["machinery"] if machine["id"] == "custom-legacy-machine")
        assert migrated_machine["include_in_capacity"] == "No"
        assert migrated_machine["include_in_collection_capacity"] == "No"
        assert migrated_machine["installation_area_m2"] is None
        migrated_facility = next(facility for facility in state["plans"][0]["data"]["facilities"] if facility["id"] == "milling")
        assert migrated_facility["construction_alternatives"][0]["costs_usd"]["structure"] == 56
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_collection_tariff_units_are_converted_once_and_traced():
    parameters = params()
    parameters.update({
        "area_ha": 500,
        "tree_density_per_ha": 200,
        "yield_per_tree_kg_year": 6.8,
        "collection_efficiency_pct": 70,
        "collection_loss_pct": 5,
        "processing_capacity_t_per_hour": 2,
        "machine_availability_pct": 100,
        "harvest_cost_ars_per_kg": 45,
        "collection_cost_unit": "t",
    })

    per_tonne = simulate(parameters)
    assert per_tonne["production"]["collected_kg"] == pytest.approx(452_200)
    assert per_tonne["financial"]["collection_cost_trace"]["normalized_rate_per_kg"] == pytest.approx(0.045)
    assert per_tonne["financial"]["harvest_cost_ars_year"] == pytest.approx(20_349)
    sensitivity_t = next(row for row in sensitivity(parameters) if row["case"] == "Recolección 700 t")
    assert sensitivity_t["collection_cost_trace"]["input_unit"] == "project_currency/t"
    assert sensitivity_t["collection_cost_trace"]["normalized_rate_per_kg"] == pytest.approx(0.7)
    assert sensitivity_t["cost_breakdown"]["harvest"] == pytest.approx(316_540)

    parameters["collection_cost_unit"] = "kg"
    per_kg = simulate(parameters)
    assert per_kg["financial"]["harvest_cost_ars_year"] == pytest.approx(20_349_000)
    sensitivity_kg = next(row for row in sensitivity(parameters) if row["case"] == "Costo de recolección +20%")
    assert sensitivity_kg["collection_cost_trace"]["input_unit"] == "project_currency/kg"
    assert sensitivity_kg["cost_breakdown"]["harvest"] == pytest.approx(24_418_800)
    assert per_kg["financial"]["harvest_cost_ars_year"] == pytest.approx(
        per_tonne["financial"]["harvest_cost_ars_year"] * 1000
    )

    parameters["collection_cost_unit"] = "jornada"
    per_day = simulate(parameters)
    assert per_day["financial"]["harvest_cost_ars_year"] == pytest.approx(45 * parameters["campaign_days"])


def test_demo_hackathon_is_an_independent_idempotent_copy_with_canonical_prices(tmp_path):
    store = AgroYieldStore(tmp_path / "state.json")
    state = store.state()
    project_id = state["projects"][0]["id"]
    historical = {
        item["id"]: (copy.deepcopy(item["parameters"]), copy.deepcopy(item["commercial_profile"]))
        for item in state["scenarios"]
    }
    demo, created = store.create_demo_hackathon_scenario(project_id)
    assert created is True
    assert demo["name"] == "Demo Hackathon"
    assert demo["id"] not in historical
    for item in store.state()["scenarios"]:
        if item["id"] in historical:
            assert item["parameters"] == historical[item["id"]][0]
            assert item["commercial_profile"] == historical[item["id"]][1]

    updated = copy.deepcopy(demo["parameters"])
    updated["area_ha"] = 321
    profile = copy.deepcopy(demo["commercial_profile"])
    profile_price = profile["lines"][0]["price_value"]
    updated["flour_price"] = profile_price + 987_654
    store.update_scenario(demo["id"], demo["name"], updated, profile)
    run = store.run_scenario(demo["id"])
    assert run["parameters"]["flour_price"] != profile_price
    assert run["result"]["commercial"]["revenue_breakdown"][0]["price_value"] == pytest.approx(profile_price)

    existing, created_again = store.create_demo_hackathon_scenario(project_id)
    assert created_again is False
    assert existing["id"] == demo["id"]
    assert len([item for item in store.state()["scenarios"] if item["name"] == "Demo Hackathon"]) == 1


def test_demo_hackathon_seeds_explicit_collection_rate_and_unvalidated_cost_defaults(tmp_path):
    store = AgroYieldStore(tmp_path / "demo-costs.json")
    project_id = store.state()["projects"][0]["id"]
    historical = {
        item["id"]: copy.deepcopy(item["parameters"])
        for item in store.state()["scenarios"]
    }

    demo, created = store.create_demo_hackathon_scenario(project_id)
    assert created is True
    assert demo["parameters"]["harvest_cost_ars_per_kg"] == 450
    assert demo["parameters"]["collection_cost_unit"] == "t"
    assert demo["parameters"]["manual_collection_pct"] == 100
    assert demo["parameters"]["mechanized_collection_pct"] == 0
    assert demo["parameters"]["personnel_cost_ars_year"] == DEFAULT_PARAMETERS["personnel_cost_ars_year"]
    assert demo["parameters"]["capex_ars"] == DEFAULT_PARAMETERS["capex_ars"]
    for item in store.state()["scenarios"]:
        if item["id"] in historical:
            assert item["parameters"] == historical[item["id"]]

    parameters = copy.deepcopy(demo["parameters"])
    parameters.update({
        "area_ha": 500,
        "yield_per_tree_kg_year": 6.8,
        "collection_efficiency_pct": 70,
        "machine_availability_pct": 60,
    })
    result = simulate(parameters)
    assert result["production"]["collected_kg"] == pytest.approx(452_200)
    assert result["financial"]["harvest_cost_ars_year"] == pytest.approx(203_490)
    assert result["financial"]["collection_cost_trace"]["normalized_rate_per_kg"] == pytest.approx(0.45)
    assert result["financial"]["collection_cost_trace"]["formula"] == "toneladas recolectadas × tarifa por tonelada"

    cases = {row["case"]: row for row in sensitivity(parameters)}
    assert cases["Recolección 300 t"]["cost_breakdown"]["harvest"] == pytest.approx(135_660)
    assert cases["Recolección 450 t"]["cost_breakdown"]["harvest"] == pytest.approx(203_490)
    assert cases["Recolección 700 t"]["cost_breakdown"]["harvest"] == pytest.approx(316_540)
    assert cases["Recolección 300 t"]["ebitda_ars"] > cases["Recolección 700 t"]["ebitda_ars"]


def test_existing_demo_cost_reset_is_explicit_audited_and_preserves_non_cost_inputs(tmp_path):
    store = AgroYieldStore(tmp_path / "demo-reset.json")
    project_id = store.state()["projects"][0]["id"]
    demo, _ = store.create_demo_hackathon_scenario(project_id)
    altered = copy.deepcopy(demo["parameters"])
    altered.update({
        "yield_per_tree_kg_year": 7.25,
        "harvest_cost_ars_per_kg": 45,
        "collection_cost_unit": "kg",
        "personnel_cost_ars_year": 22_000_000,
        "capex_ars": 120_000_000,
    })
    store.update_scenario(demo["id"], demo["name"], altered, demo["commercial_profile"])
    historical_before = {
        item["id"]: copy.deepcopy(item["parameters"])
        for item in store.state()["scenarios"] if item["id"] != demo["id"]
    }

    reset = store.reset_demo_economic_inputs(demo["id"])
    updated = reset["scenario"]
    assert reset["migration"]["before"]["harvest_cost_ars_per_kg"] == 45
    assert reset["migration"]["after"]["harvest_cost_ars_per_kg"] == 450
    assert updated["parameters"]["collection_cost_unit"] == "t"
    assert updated["parameters"]["personnel_cost_ars_year"] == DEFAULT_PARAMETERS["personnel_cost_ars_year"]
    assert updated["parameters"]["capex_ars"] == DEFAULT_PARAMETERS["capex_ars"]
    assert updated["parameters"]["yield_per_tree_kg_year"] == 7.25
    assert len(updated["economic_migration_history"]) == 1
    assert {
        item["id"]: item["parameters"]
        for item in store.state()["scenarios"] if item["id"] != demo["id"]
    } == historical_before
    assert store.reset_demo_economic_inputs(demo["id"])["migration"] is None


def test_legacy_collection_unit_stays_unset_when_other_fields_are_edited(tmp_path):
    store = AgroYieldStore(tmp_path / "legacy-state.json")
    base = next(item for item in store._data["scenarios"] if item["name"] == "Base")
    base["parameters"].pop("collection_cost_unit", None)
    parameters = copy.deepcopy(base["parameters"])
    parameters["area_ha"] += 1

    updated = store.update_scenario(base["id"], base["name"], parameters)
    assert "collection_cost_unit" not in updated["parameters"]
    assert updated["parameters"]["harvest_cost_ars_per_kg"] == parameters["harvest_cost_ars_per_kg"]


def test_demo_copy_uses_new_rate_without_reinterpreting_legacy_source(tmp_path):
    store = AgroYieldStore(tmp_path / "demo-legacy-unit.json")
    project_id = store.state()["projects"][0]["id"]
    base = next(item for item in store._data["scenarios"] if item["project_id"] == project_id and item["name"] == "Base")
    base["parameters"].pop("collection_cost_unit", None)
    base["parameters"]["harvest_cost_ars_per_kg"] = 45

    demo, _ = store.create_demo_hackathon_scenario(project_id)
    assert demo["parameters"]["collection_cost_unit"] == "t"
    assert demo["parameters"]["harvest_cost_ars_per_kg"] == 450
    assert simulate(demo["parameters"])["financial"]["collection_cost_trace"]["input_unit"] == "project_currency/t"
    assert base["parameters"]["harvest_cost_ars_per_kg"] == 45
    assert "collection_cost_unit" not in store._scenario(base["id"])["parameters"]


def test_store_seeds_demo_and_persists_independent_scenarios_and_runs(tmp_path):
    data_file = tmp_path / "nested" / "state.json"
    store = AgroYieldStore(data_file)
    initial = store.state()
    assert initial["projects"][0]["area_ha"] == 200
    assert initial["projects"][0]["currency"] == "USD"
    assert len(initial["plans"][0]["data"]["machinery"]) >= 40
    assert initial["plans"][0]["results"][1]["forest"]["production_reference_t"] == 340
    assert [scenario["name"] for scenario in initial["scenarios"]] == ["Conservador", "Base", "Optimista"]

    project = store.add_project(project_payload())
    new_plan = next(item for item in store.state()["plans"] if item["project_id"] == project["id"])
    assert new_plan["data"]["forest"]["total_surface_ha"] == 40
    scenario = next(item for item in store.state()["scenarios"] if item["project_id"] == project["id"])
    duplicate = store.duplicate_scenario(scenario["id"])
    changed = params()
    changed["area_ha"] = 80
    updated = store.update_scenario(duplicate["id"], "Mecanizado", changed)
    assert updated["parameters"]["area_ha"] == 80
    assert store.state()["scenarios"][-2]["parameters"]["area_ha"] == 40

    run = store.run_scenario(duplicate["id"])
    assert run["parameters"]["area_ha"] == 80
    assert run["parameters"]["flour_price_unit"] == "kg"
    assert run["result"]["production"]["estimated_trees"] == 16_000
    assert store.saved_run(run["id"])["id"] == run["id"]
    reloaded = AgroYieldStore(data_file)
    assert reloaded.saved_run(run["id"])["parameters"]["area_ha"] == 80
    with pytest.raises(ValueError, match="al menos un escenario"):
        only_scenario_store = AgroYieldStore(tmp_path / "single.json")
        only_project = only_scenario_store.add_project(project_payload("Único"))
        only_scenario = next(item for item in only_scenario_store.state()["scenarios"] if item["project_id"] == only_project["id"])
        only_scenario_store.delete_scenario(only_scenario["id"])


def test_delete_project_removes_only_its_associated_data_and_persists(tmp_path):
    data_file = tmp_path / "delete-project.json"
    store = AgroYieldStore(data_file)
    original_project_id = store.state()["projects"][0]["id"]
    original_scenario_id = next(
        item["id"] for item in store.state()["scenarios"] if item["project_id"] == original_project_id
    )
    original_run = store.run_scenario(original_scenario_id)

    deleted_project = store.add_project(project_payload("Proyecto para eliminar"))
    deleted_scenario_id = next(
        item["id"] for item in store.state()["scenarios"] if item["project_id"] == deleted_project["id"]
    )
    deleted_run = store.run_scenario(deleted_scenario_id)
    store._data["price_migrations"] = [
        {"project_id": original_project_id, "status": "applied"},
        {"project_id": deleted_project["id"], "status": "applied"},
    ]
    store._commit()

    store.delete_project(deleted_project["id"])
    state = store.state()
    reloaded = AgroYieldStore(data_file).state()

    assert [item["id"] for item in state["projects"]] == [original_project_id]
    assert all(item["project_id"] == original_project_id for item in state["scenarios"])
    assert all(item["project_id"] == original_project_id for item in state["plans"])
    assert [item["id"] for item in state["runs"]] == [original_run["id"]]
    assert state["price_migrations"] == [{"project_id": original_project_id, "status": "applied"}]
    assert [item["id"] for item in reloaded["projects"]] == [original_project_id]
    assert deleted_run["id"] not in {item["id"] for item in reloaded["runs"]}


def test_http_delete_project_route_and_confirmation_ui(tmp_path):
    store = AgroYieldStore(tmp_path / "delete-project-http.json")
    project = store.add_project(project_payload("Borrar desde API"))
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"

    def request(path, method="GET"):
        return urlopen(Request(base_url + path, method=method), timeout=3)

    try:
        with request("/static/app.js") as response:
            app_js = response.read()
            assert b'data-action="delete-project"' in app_js
            assert "Los reportes y datos asociados también se borrarán".encode() in app_js

        with request(f"/api/projects/{project['id']}", "DELETE") as response:
            assert response.status == 200
            assert json.loads(response.read()) == {"ok": True}
        with request("/api/state") as response:
            state = json.loads(response.read())
            assert project["id"] not in {item["id"] for item in state["projects"]}
            assert project["id"] not in {item["project_id"] for item in state["scenarios"]}
            assert project["id"] not in {item["project_id"] for item in state["plans"]}

        with pytest.raises(HTTPError) as error:
            request(f"/api/projects/{project['id']}", "DELETE")
        assert error.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_legacy_price_parameters_are_not_rewritten_when_store_is_loaded(tmp_path):
    data_file = tmp_path / "legacy-prices.json"
    store = AgroYieldStore(data_file)
    state = store.state()
    scenario = state["scenarios"][0]
    for current_key, legacy_key, unit_key in (
        ("flour_price", "flour_price_per_kg", "flour_price_unit"),
        ("seed_price", "seed_price_per_kg", "seed_price_unit"),
        ("byproduct_price", "byproduct_price_per_kg", "byproduct_price_unit"),
    ):
        scenario["parameters"][legacy_key] = scenario["parameters"].pop(current_key)
        scenario["parameters"].pop(unit_key)
    data_file.write_text(json.dumps(state), encoding="utf-8")
    original_bytes = data_file.read_bytes()

    loaded = AgroYieldStore(data_file)
    saved_scenario, _ = loaded.scenario_report(scenario["id"])
    result = simulate(saved_scenario["parameters"])

    assert data_file.read_bytes() == original_bytes
    assert "flour_price_per_kg" in saved_scenario["parameters"]
    assert result["parameters"]["flour_price_unit"] == "kg"
    assert json.loads(data_file.read_text(encoding="utf-8"))["version"] == 1


@pytest.mark.parametrize("currency", ["USD", "USDM", "DJED"])
def test_new_projects_accept_usd_and_cardano_stablecoin_units(tmp_path, currency):
    store = AgroYieldStore(tmp_path / f"{currency}.json")
    payload = project_payload()
    payload["currency"] = currency

    project = store.add_project(payload)

    assert project["currency"] == currency
    scenario = next(item for item in store.state()["scenarios"] if item["project_id"] == project["id"])
    assert store.run_scenario(scenario["id"])["currency"] == currency


def test_ars_is_only_preserved_for_existing_legacy_projects(tmp_path):
    data_file = tmp_path / "legacy.json"
    original = AgroYieldStore(data_file)
    data = original.state()
    project_id = data["projects"][0]["id"]
    data["projects"][0]["currency"] = "ARS"
    data_file.write_text(json.dumps(data), encoding="utf-8")

    legacy = AgroYieldStore(data_file)
    assert legacy.update_project(project_id, {})["currency"] == "ARS"

    payload = project_payload("Nuevo proyecto")
    payload["currency"] = "ARS"
    with pytest.raises(ValueError, match="USD o una stablecoin"):
        legacy.add_project(payload)


def test_http_ui_simulation_persistence_and_csv_export(tmp_path):
    store = AgroYieldStore(tmp_path / "state.json")
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"

    def request(path, method="GET", body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = Request(base_url + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        return urlopen(req, timeout=3)

    try:
        with request("/") as response:
            assert response.status == 200
            page = response.read()
            assert b"AgroYield" in page
            assert b'value="USDM"' in page
            assert b'value="DJED"' in page
            assert response.headers["Content-Security-Policy"]
        with request("/static/app.js") as response:
            app_js = response.read()
            assert b"/api/simulate" in app_js
            assert b"renderFinancialTrace" in app_js
            assert b"price-unit-input" in app_js
            assert b"Supuestos comerciales y trazabilidad" in app_js
            assert b"include_in_projection" in app_js
            assert b"Procesado (t/a\xc3\xb1o)" in app_js
            assert b"no hay tarifas diferenciadas" in app_js
        with request("/static/planning.js") as response:
            planning_ui = response.read()
            assert b"renderMachinery" in planning_ui
            assert b"infrastructure" in planning_ui
            assert b"workforce" in planning_ui
            assert b"Alternativas constructivas" in planning_ui
            assert b"Descargar expediente t\xc3\xa9cnico-econ\xc3\xb3mico" in planning_ui
        with request("/static/planning.css") as response:
            assert b"plan-metrics-grid" in response.read()

        state = json.loads(request("/api/state").read())
        assert len(state["scenarios"]) == 3
        assert all("commercial_profile" in scenario for scenario in state["scenarios"])
        planning = state["plans"][0]
        planning["data"]["forest"]["total_surface_ha"] = 210
        planning["data"]["budget"][0]["capex_usd"] = 1000
        mill = next(facility for facility in planning["data"]["facilities"] if facility["id"] == "milling")
        mill["construction_alternatives"][0]["costs_usd"]["structure"] = 123
        planning["data"]["site_services"][0].update({"capex_usd": 50, "opex_usd_year": 20})
        planning["data"]["workforce"][0].update({"quantity": 1, "monthly_salary_usd": 1000, "social_charges_pct": 30, "months_per_year": 12})
        with request(f"/api/planning/{planning['project_id']}", "PUT", planning["data"]) as response:
            assert response.status == 200
        updated_state = json.loads(request("/api/state").read())
        updated_plan = updated_state["plans"][0]
        assert updated_plan["data"]["forest"]["total_surface_ha"] == 210
        updated_budget = updated_plan["results"][0]["budget"]
        assert updated_budget["facility_capex_usd"] == 123
        assert updated_budget["site_services_capex_usd"] == 50
        assert updated_budget["payroll_opex_usd_year"] == 15600
        assert updated_budget["total_funding_target_usd"] == 16793
        with request(f"/api/planning/{planning['project_id']}/report.json") as response:
            report = json.loads(response.read())
            assert response.headers["Content-Disposition"].startswith("attachment;")
            assert report["report_type"] == "Expediente técnico-económico AgroFi"
            assert report["project"]["id"] == planning["project_id"]
            assert len(report["plan"]["results"]) == 3
            assert report["plan"]["results"][0]["budget"]["facilities"]
        scenario = state["scenarios"][1]
        with request("/api/simulate", "POST", {
            "parameters": scenario["parameters"],
            "commercial_profile": scenario["commercial_profile"],
            "currency": "USD",
        }) as response:
            payload = json.loads(response.read())
            result = payload["result"]
            assert result["industrial"]["mass_balance_difference_kg"] == pytest.approx(0, abs=1e-8)
            assert result["commercial"]["market_trace"]
            assert result["commercial"]["products"]["flour"]["saleable_kg"] > 0
            sensitivity_rows = payload["sensitivity"]
            availability_case = next(row for row in sensitivity_rows if row["case"] == "Disponibilidad de planta 60%")
            assert availability_case["applied_parameters"]["machine_availability_pct"] == 60
            assert availability_case["production_detail"]["processable_tonnes"] == pytest.approx(
                result["production"]["collected_tonnes"]
            )
            assert "no limita el volumen procesado" in availability_case["note"]
            mechanization_case = next(row for row in sensitivity_rows if row["case"] == "Mecanización +20 puntos")
            assert mechanization_case["mechanization_economics_modelled"] is False

        with request(f"/api/scenarios/{scenario['id']}/run", "POST", {}) as response:
            run = json.loads(response.read())["run"]
            assert response.status == 201
        with request(f"/api/runs/{run['id']}.csv") as response:
            content = response.read().decode("utf-8-sig")
            rows = list(csv.DictReader(io.StringIO(content)))
            assert response.headers["Content-Disposition"].startswith("attachment;")
            assert rows[0]["proyecto"] == "Explotación de algarrobales naturales de Pipanaco"
            assert rows[0]["moneda"] == "USD"
            assert float(rows[0]["param_area_ha"]) == 200
            assert "ingresos_anuales_USD_anio" in rows[0]
            assert "costos_operativos_anuales_USD_anio" in rows[0]
            assert "van_USD" in rows[0]
            assert "trazabilidad_canales_json" in rows[0]
            assert "precio_harina_USD_kg" in rows[0]
            assert rows[0]["param_flour_price_unit"] == "kg"
            revenue_trace = json.loads(rows[0]["trazabilidad_ingresos_json"])
            assert revenue_trace[0]["price_unit"] == "kg"
            market_trace = json.loads(rows[0]["trazabilidad_canales_json"])
            assert market_trace[0]["market"] == "unassigned"
            assert market_trace[0]["status"] == "estimate"
            assert float(rows[0]["ingreso_harina_USD_anio"]) == pytest.approx(revenue_trace[0]["revenue"])
            costs = json.loads(rows[0]["costos_operativos_detalle_json"])
            assert sum(costs.values()) == pytest.approx(float(rows[0]["costos_operativos_anuales_USD_anio"]))
            cash_flow = json.loads(rows[0]["flujos_caja_van_json"])
            assert len(cash_flow) == scenario["parameters"]["evaluation_years"] + 1

        with pytest.raises(HTTPError) as error:
            request("/api/simulate", "POST", {"parameters": {"area_ha": -1}})
        assert error.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_http_demo_hackathon_and_tokenization_configuration_routes(tmp_path):
    store = AgroYieldStore(tmp_path / "tokenization-state.json")
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"

    def request(path, method="GET", body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = Request(base_url + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        return urlopen(req, timeout=3)

    try:
        with request("/") as response:
            assert b"Financiaci\xc3\xb3n tokenizada" in response.read()
        with request("/static/tokenization.js") as response:
            assert b"signTx" in response.read()
        state = json.loads(request("/api/state").read())
        project = state["projects"][0]
        historical_ids = {item["id"] for item in state["scenarios"]}
        with request("/api/scenarios/demo-hackathon", "POST", {"project_id": project["id"]}) as response:
            assert response.status == 201
            demo = json.loads(response.read())["scenario"]
        assert demo["name"] == "Demo Hackathon"
        assert demo["id"] not in historical_ids
        assert demo["parameters"]["harvest_cost_ars_per_kg"] == 450
        assert demo["parameters"]["collection_cost_unit"] == "t"
        with request("/api/scenarios/demo-hackathon", "POST", {"project_id": project["id"]}) as response:
            assert response.status == 200
            assert json.loads(response.read())["scenario"]["id"] == demo["id"]
        changed_demo = copy.deepcopy(demo["parameters"])
        changed_demo["harvest_cost_ars_per_kg"] = 45
        changed_demo["collection_cost_unit"] = "kg"
        store.update_scenario(demo["id"], demo["name"], changed_demo, demo["commercial_profile"])
        with request(f"/api/scenarios/{demo['id']}/demo-costs", "POST", {}) as response:
            reset = json.loads(response.read())
            assert reset["scenario"]["parameters"]["harvest_cost_ars_per_kg"] == 450
            assert reset["migration"]["before"]["harvest_cost_ars_per_kg"] == 45

        token_config = {
            "name": "Pipanaco AgroToken", "symbol": "PIPA", "total_supply_tokens": 20_000,
            "decimals": 2, "funding_goal": 100_000, "token_price": 5,
            "economic_participation_pct": 10,
            "economic_right": "Participation subject to separate legal terms.",
            "use_of_funds": "Survey and processing setup",
            "milestones": ["Complete forest survey"],
        }
        with request("/api/tokenization/config", "POST", {
            "project_id": project["id"], "scenario_id": demo["id"], "config": token_config,
        }) as response:
            assert response.status == 200
        saved = json.loads(request("/api/state").read())["tokenizations"][0]
        assert saved["scenario_id"] == demo["id"]
        assert saved["config"]["atomic_supply"] == 2_000_000
        assert saved["config"]["currency"] == "USD"
        assert "mnemonic" not in json.dumps(saved).lower()

        policy_id = "cd" * 28
        asset_name_hex = token_config["name"].encode("utf-8").hex()
        prepare_id = "ab" * 16
        tx_hash = "ef" * 32
        prepared = {
            "tx_body_hash": tx_hash,
            "seed": {"tx_hash": "12" * 32, "output_index": 0},
            "policy_id": policy_id,
            "asset_name_hex": asset_name_hex,
            "asset_id": f"{policy_id}.{asset_name_hex}",
            "asset_unit": f"{policy_id}{asset_name_hex}",
            "atomic_supply": 2_000_000,
            "display_supply": 20_000,
            "decimals": 2,
            "explorer_asset_url": f"https://preprod.cardanoscan.io/token/{policy_id}{asset_name_hex}",
        }
        store.register_token_preparation(project["id"], prepare_id, demo["id"], saved["config"], prepared)
        metadata_path = f"/api/tokenization/metadata/{project['id']}/{prepare_id}.json"
        with pytest.raises(HTTPError) as pending:
            request(metadata_path)
        assert pending.value.code == 409
        store.mark_token_submitted(project["id"], prepare_id, tx_hash)
        store.record_token_confirmation(project["id"], prepare_id, {
            "status": "confirmed", "tx_hash": tx_hash, "block": "34" * 32, "block_height": 7,
        })
        with request(metadata_path) as response:
            mapping = json.loads(response.read())
            assert response.headers["Content-Disposition"].endswith(f'{prepared["asset_unit"]}.json"')
        assert mapping == {
            "subject": prepared["asset_unit"],
            "name": {"sequenceNumber": 0, "value": token_config["name"], "signatures": []},
            "description": {"sequenceNumber": 0, "value": token_config["economic_right"], "signatures": []},
            "ticker": {"sequenceNumber": 0, "value": token_config["symbol"], "signatures": []},
            "decimals": {"sequenceNumber": 0, "value": token_config["decimals"], "signatures": []},
        }
        assert historical_ids == {item["id"] for item in json.loads(request("/api/state").read())["scenarios"] if item["name"] != "Demo Hackathon"}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)