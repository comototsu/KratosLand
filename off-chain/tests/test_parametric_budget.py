import copy
import math

import pytest

from agroyield.parametric_budget import calculate_parametric_budget, default_cost_model, validate_cost_model


def trace(status="Cotizado"):
    return {"source": "Cotización de prueba", "date": "2026-12-13", "status": status}


def complete_inputs():
    inputs = default_cost_model()
    inputs["personnel"] = [{
        "id": "operator-1", "role": "Operador", "employment_type": "Permanente",
        "quantity": 2, "hours_per_week": 40, "monthly_salary_usd": 1000,
        "social_charges_pct": 30, "months_per_year": 12, **trace(),
    }]
    inputs["energy"].update({"tariff_usd_per_kwh": 0.1, "reviewed": True, **trace()})
    inputs["energy"]["equipment"] = [{
        "id": "motor-1", "name": "Motor", "quantity": 2, "power_kw": 10,
        "load_factor_pct": 50, "hours_per_day": 8, "days_per_year": 100,
        "energy_kwh_per_t": None, "throughput_basis": "processed", **trace(),
    }]
    inputs["fuel"].update({"reviewed": True, **trace()})
    inputs["fuel"]["equipment"] = [{
        "id": "tractor-1", "name": "Tractor", "quantity": 1,
        "liters_per_hour": 5, "hours_per_year": 100, "price_usd_per_liter": 2,
        **trace(),
    }]
    inputs["collection"].update({
        "method": "per_tonne", "cost_usd_per_tonne": 20,
        "manual_share_pct": 60, "mechanized_share_pct": 40,
        "distance_to_collection_km": 3, **trace(),
    })
    inputs["transport"].update({
        "method": "per_vehicle_km", "distance_km": 100,
        "vehicle_capacity_t": 10, "rate_usd_per_vehicle_km": 2,
        "return_trip": True, **trace(),
    })
    inputs["industrial"].update({
        "maintenance_usd_per_year": 1000,
        "inputs_usd_per_processed_tonne": 5,
        "packaging_usd_per_sold_kg": 0.2,
        "other_opex_usd_per_year": 500,
        "working_capital_months": 2, **trace(),
    })
    inputs["investments"] = [{
        "id": "equipment-1", "name": "Equipo", "category": "Maquinaria",
        "quantity": 2, "unit": "unidad", "unit_cost_usd": 5000, **trace(),
    }]
    inputs["investment_reviewed"] = True
    inputs["financial"].update({"discount_rate_pct": 10, "evaluation_years": 5, **trace()})
    return inputs


def operation():
    return {
        "collected_t": 100,
        "processed_t": 80,
        "sold_kg": 50000,
        "revenue_usd_year": 100000,
        "revenue_complete": True,
        "collection_days": 90,
    }


def test_parametric_cost_formulas_and_financial_outputs():
    inputs = complete_inputs()
    inputs["personnel"][0]["hours_per_week"] = None
    result = calculate_parametric_budget(inputs, operation())

    assert result["personnel_opex_usd_year"] == pytest.approx(31_200)
    assert result["energy"]["consumption_kwh_year"] == pytest.approx(8_000)
    assert result["energy"]["opex_usd_year"] == pytest.approx(800)
    assert result["fuel"]["consumption_liters_year"] == pytest.approx(500)
    assert result["fuel"]["opex_usd_year"] == pytest.approx(1_000)
    assert result["collection"]["opex_usd_year"] == pytest.approx(2_000)
    assert result["transport"]["trips"] == 10
    assert result["transport"]["opex_usd_year"] == pytest.approx(4_000)
    assert result["industrial_opex_usd_year"] == pytest.approx(11_900)
    assert result["capex_usd"] == pytest.approx(10_000)
    assert result["working_capital_usd"] == pytest.approx(result["opex_usd_year"] / 12 * 2)
    assert result["ebitda_usd_year"] == pytest.approx(100_000 - result["opex_usd_year"])
    assert result["cash_flow_table"][0]["net_cash_flow_usd"] == pytest.approx(
        -(result["capex_usd"] + result["working_capital_usd"])
    )
    assert result["npv_usd"] == pytest.approx(
        sum(row["present_value_usd"] for row in result["cash_flow_table"])
    )
    assert result["irr_pct"] is not None
    assert result["funding_target_usd"] == pytest.approx(
        result["capex_usd"] + result["opex_usd_year"] + result["working_capital_usd"]
    )


def test_empty_cost_model_is_incomplete_not_zero_cost_or_zero_funding():
    result = calculate_parametric_budget(default_cost_model(), operation())

    assert result["opex_usd_year"] is None
    assert result["capex_usd"] is None
    assert result["ebitda_usd_year"] is None
    assert result["npv_usd"] is None
    assert result["funding_target_usd"] is None
    assert result["completeness"] == "incompleto"
    assert result["known_opex_subtotal_usd_year"] == 0


def test_collection_modes_are_exclusive_and_crew_capacity_is_reported():
    inputs = complete_inputs()
    inputs["collection"].update({
        "method": "crew", "manual_share_pct": 100, "mechanized_share_pct": 0,
        "crew_count": 2, "productivity_t_per_worker_day": 1,
        "daily_cost_usd_per_worker": 100, "tools_cost_usd_per_worker_day": 0,
        "supervision_pct": 0,
        "cost_usd_per_tonne": 10,
    })
    result = calculate_parametric_budget(inputs, operation())

    assert result["collection"]["worker_days"] == pytest.approx(100)
    assert result["collection"]["crew_days_required"] == pytest.approx(50)
    assert result["collection"]["opex_usd_year"] == pytest.approx(10_000)
    assert result["collection"]["capacity_sufficient"] is True

    invalid = copy.deepcopy(inputs)
    invalid["collection"]["manual_share_pct"] = 60
    invalid["collection"]["mechanized_share_pct"] = 50
    with pytest.raises(ValueError, match="sumar 100%"):
        validate_cost_model(invalid)

    duplicate = copy.deepcopy(inputs)
    duplicate["collection"].update({
        "method": "crew", "manual_share_pct": 100, "mechanized_share_pct": 0,
        "crew_count": 2, "productivity_t_per_worker_day": 1,
        "daily_cost_usd_per_worker": 100, "tools_cost_usd_per_worker_day": 0,
        "supervision_pct": 0,
    })
    duplicate["personnel"][0].update({"id": "harvesting", "role": "Cuadrilla de recolección"})
    with pytest.raises(ValueError, match="personal.*duplicado"):
        calculate_parametric_budget(duplicate, operation())


def test_hourly_manual_collection_includes_idle_time_tools_supervision_and_mechanized_service():
    inputs = complete_inputs()
    inputs["collection"].update({
        "method": "crew", "manual_share_pct": 60, "mechanized_share_pct": 40,
        "crew_count": 2, "productivity_t_per_worker_day": None,
        "hours_per_worker_day": 8, "unproductive_time_pct": 25,
        "productivity_kg_per_worker_hour": 100,
        "daily_cost_usd_per_worker": 100, "tools_cost_usd_per_worker_day": 5,
        "supervision_pct": 10, "mechanized_cost_usd_per_tonne": 20,
    })

    result = calculate_parametric_budget(inputs, operation())
    collection = result["collection"]

    assert collection["effective_hours_per_worker_day"] == pytest.approx(6)
    assert collection["productivity_t_per_worker_day"] == pytest.approx(0.6)
    assert collection["worker_days"] == pytest.approx(100)
    assert collection["crew_days_required"] == pytest.approx(50)
    assert collection["manual_labor_cost_usd"] == pytest.approx(10_000)
    assert collection["tools_cost_usd"] == pytest.approx(500)
    assert collection["supervision_cost_usd"] == pytest.approx(1_000)
    assert collection["mechanized_service_cost_usd"] == pytest.approx(800)
    assert collection["opex_usd_year"] == pytest.approx(12_300)
    assert collection["capacity_sufficient"] is True
    assert collection["missing_inputs"] == []

    ambiguous = copy.deepcopy(inputs)
    ambiguous["collection"]["productivity_t_per_worker_day"] = 0.5
    with pytest.raises(ValueError, match="no ambas"):
        validate_cost_model(ambiguous)


def test_energy_specific_consumption_uses_processed_mass_once():
    inputs = complete_inputs()
    inputs["energy"]["equipment"] = [{
        "id": "mill", "name": "Molino", "quantity": 1, "power_kw": None,
        "load_factor_pct": None, "hours_per_day": None, "days_per_year": None,
        "energy_kwh_per_t": 25, "throughput_basis": "processed", **trace(),
    }]
    result = calculate_parametric_budget(inputs, operation())

    assert result["energy"]["consumption_kwh_year"] == pytest.approx(2_000)
    assert result["energy"]["opex_usd_year"] == pytest.approx(200)


def test_invalid_or_untraced_parameter_values_are_rejected():
    inputs = complete_inputs()
    inputs["energy"]["tariff_usd_per_kwh"] = -1
    with pytest.raises(ValueError, match="Tarifa eléctrica"):
        validate_cost_model(inputs)

    inputs = complete_inputs()
    inputs["fuel"]["equipment"][0]["status"] = "Supuesto"
    with pytest.raises(ValueError, match="estado"):
        validate_cost_model(inputs)


def test_funding_need_does_not_depend_on_revenue_or_discounted_return_inputs():
    inputs = complete_inputs()
    inputs["financial"]["discount_rate_pct"] = None
    inputs["financial"]["evaluation_years"] = None
    op = operation()
    op["revenue_usd_year"] = None
    op["revenue_complete"] = False

    result = calculate_parametric_budget(inputs, op)

    assert result["funding_target_usd"] is not None
    assert result["funding_units_needed"] == math.ceil(result["funding_target_usd"] / 5)
    assert result["ebitda_usd_year"] is None
    assert result["npv_usd"] is None


def test_known_payroll_is_visible_as_partial_without_claiming_complete_opex():
    inputs = complete_inputs()
    inputs["personnel"].append({
        "id": "seasonal", "role": "Operario estacional", "employment_type": "Estacional",
        "quantity": 1, "hours_per_week": None, "monthly_salary_usd": None,
        "social_charges_pct": None, "months_per_year": 3, **trace(),
    })

    result = calculate_parametric_budget(inputs, operation())

    assert result["personnel_opex_usd_year"] is None
    assert result["personnel_known_subtotal_usd_year"] == pytest.approx(31_200)
    assert result["opex_usd_year"] is None
    assert result["known_opex_subtotal_usd_year"] > 31_200


def test_legacy_plan_scenarios_get_independent_empty_cost_models():
    plan = {"scenarios": [{"id": "conservative"}, {"id": "base"}, {"id": "optimistic"}]}
    normalized = [validate_cost_model(scenario.get("economic_inputs")) for scenario in plan["scenarios"]]
    normalized[0]["financial"]["discount_rate_pct"] = 10

    assert normalized[1]["financial"]["discount_rate_pct"] is None
    assert normalized[2]["financial"]["discount_rate_pct"] is None