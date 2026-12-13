"""Commercial price sensitivity built on the existing AgroYield engine."""

from __future__ import annotations

import copy
import math
from typing import Any

from .commercial import PRODUCTS, default_commercial_profile, simulate_commercial, validate_commercial_profile

HYPOTHESIS_USD_PER_TONNE = {"flour": 1020.0, "seeds": 500.0, "byproducts": 120.0}
_MAX_PRICE = 1_000_000_000_000
_HYPOTHESIS_NOTE = "Hipótesis de unidad para análisis; no es una cotización comercial."


def make_unit_hypothesis_profile(profile: Any, project_currency: str, unit: str) -> dict[str, Any]:
    """Return a detached profile using the user's USD/t hypothesis or its exact USD/kg equivalent."""
    if project_currency != "USD":
        raise ValueError("La prueba de precios USD requiere un proyecto denominado en USD; no se aplica conversión implícita.")
    if unit not in {"kg", "t"}:
        raise ValueError("La unidad de la hipótesis debe ser kg o t.")
    prices = {
        product: {
            "value": value if unit == "t" else value / 1000,
            "unit": unit,
        }
        for product, value in HYPOTHESIS_USD_PER_TONNE.items()
    }
    return make_price_profile(profile, prices, project_currency, _HYPOTHESIS_NOTE)


def make_price_profile(
    profile: Any,
    prices: Any,
    project_currency: str,
    source_note: str = "Precio alternativo de sensibilidad; estimación sin cotización respaldada.",
) -> dict[str, Any]:
    """Copy a channel profile and set each product's price without changing its sales allocations."""
    if not isinstance(prices, dict) or set(prices) != set(PRODUCTS):
        raise ValueError("Ingresá un precio y unidad para harina, semillas y subproductos.")
    if not isinstance(source_note, str) or len(source_note) > 180:
        raise ValueError("La nota de fuente debe tener hasta 180 caracteres.")
    validated = validate_commercial_profile(profile, project_currency)
    result = copy.deepcopy(validated)
    clean_prices = {}
    for product_key in PRODUCTS:
        entry = prices[product_key]
        if not isinstance(entry, dict):
            raise ValueError(f"El precio de {PRODUCTS[product_key]['label']} debe incluir valor y unidad.")
        value = entry.get("value")
        unit = entry.get("unit")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"El precio de {PRODUCTS[product_key]['label']} debe ser un número finito.")
        if value < 0 or value > _MAX_PRICE:
            raise ValueError(f"El precio de {PRODUCTS[product_key]['label']} debe estar entre 0 y {_MAX_PRICE:g}.")
        if unit not in {"kg", "t"}:
            raise ValueError(f"La unidad del precio de {PRODUCTS[product_key]['label']} debe ser kg o t.")
        clean_prices[product_key] = {"value": float(value), "unit": unit}

    for line in result["lines"]:
        price = clean_prices[line["product_key"]]
        line.update(
            {
                "price_value": price["value"],
                "price_unit": price["unit"],
                "currency": project_currency,
                "fx_to_project": 1,
                "status": "estimate",
                "source": source_note,
                "counterparty": "",
                "quote_date": "",
                "source_url": "",
                "terms": source_note,
                "fx_date": "",
                "fx_source": "",
            }
        )
        if line["quality"] == "organic_certified":
            line["quality"] = "organic_pending"
            line["certification_url"] = ""
    return validate_commercial_profile(result, project_currency)


def _validated_target_rates(target_rates: Any) -> list[float]:
    if not isinstance(target_rates, list) or len(target_rates) > 10:
        raise ValueError("Ingresá hasta 10 tasas objetivo de TIR.")
    rates = []
    for rate in target_rates:
        if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(rate):
            raise ValueError("Cada tasa objetivo debe ser un número finito.")
        if rate <= -100 or rate > 1000:
            raise ValueError("Las tasas objetivo deben ser mayores a −100% y no superar 1.000%.")
        if float(rate) not in rates:
            rates.append(float(rate))
    return rates


def _price_summary(result: dict[str, Any]) -> dict[str, dict[str, float]]:
    trace = result["commercial"]["market_trace"]
    summary = {}
    for product_key in PRODUCTS:
        all_lines = [line for line in trace if line["product_key"] == product_key]
        product_lines = [
            line for line in trace
            if line["product_key"] == product_key and line["included_in_projection"]
        ]
        sold_kg = sum(line["sold_kg"] for line in product_lines)
        if sold_kg > 0:
            price_per_kg = sum(line["revenue_project_currency"] for line in product_lines) / sold_kg
        else:
            weights = [line["allocation_pct"] for line in product_lines]
            total_weight = sum(weights)
            if total_weight > 0:
                price_per_kg = sum(
                    line["price_project_per_kg"] * weight for line, weight in zip(product_lines, weights)
                ) / total_weight
            elif all_lines:
                price_per_kg = sum(line["price_project_per_kg"] for line in all_lines) / len(all_lines)
            else:
                price_per_kg = 0.0
        summary[product_key] = {
            "price_per_kg": price_per_kg,
            "price_per_t": price_per_kg * 1000,
        }
    return summary


def _price_trace(result: dict[str, Any]) -> list[dict[str, Any]]:
    fields = (
        "product_key", "quality_label", "market_label", "produced_kg", "saleable_kg",
        "allocation_pct", "reference_quantity_kg", "sold_kg", "price_value", "currency",
        "price_unit", "price_per_kg_normalized", "price_per_kg_quote", "price_per_t_quote",
        "price_project_per_kg", "fx_to_project", "revenue_project_currency", "status", "source", "counterparty", "quote_date",
        "source_url", "included_in_projection",
    )
    return [{field: line[field] for field in fields} for line in result["commercial"]["market_trace"]]


def _comparison_row(
    scenario: dict[str, Any],
    profile: dict[str, Any],
    project_currency: str,
    kind: str,
    case_name: str,
) -> dict[str, Any]:
    result = simulate_commercial(scenario["parameters"], profile, project_currency)
    financial = result["financial"]
    commercial = result["commercial"]
    industrial = result["industrial"]
    revenue_by_product = {
        key: commercial["products"][key]["revenue_project_currency"] for key in PRODUCTS
    }
    processed_kg = industrial["processable_raw_kg"]
    sold_kg = sum(commercial["products"][key]["sold_kg"] for key in PRODUCTS)
    operating_costs = financial["operating_costs_ars_year"]
    fixed_volume_contribution = 1 - result["parameters"]["commercial_cost_pct"] / 100
    fixed_volume_break_even = (
        (financial["fixed_operating_costs_ars_year"] + financial["harvest_cost_ars_year"])
        / fixed_volume_contribution
        if fixed_volume_contribution > 0
        else None
    )
    parameters = result["parameters"]
    production = result["production"]
    product_outputs = {
        "flour": industrial["flour_kg"],
        "seeds": industrial["seeds_kg"],
        "byproducts": industrial["byproducts_kg"],
    }
    product_sales = {
        key: commercial["products"][key]["sold_kg"] for key in PRODUCTS
    }
    return {
        "scenario_id": scenario["id"],
        "scenario_name": scenario["name"],
        "case_name": case_name,
        "kind": kind,
        "currency": project_currency,
        "price_set": _price_summary(result),
        "revenue_by_product": revenue_by_product,
        "revenue_total": commercial["total_revenue_ars"],
        "operating_costs": operating_costs,
        "ebitda": financial["ebitda_ars_year"],
        "break_even_revenue": fixed_volume_break_even,
        "scale_break_even_revenue": financial["break_even_revenue_ars_year"],
        "discount_rate_pct": parameters["discount_rate_pct"],
        "investment": financial["total_investment_ars"],
        "npv": financial["npv_ars"],
        "irr_pct": financial["irr_pct"],
        "payback_years": financial["payback_years"],
        "evaluation_years": result["parameters"]["evaluation_years"],
        "processed_raw_kg": processed_kg,
        "sold_product_kg": sold_kg,
        "opex_per_processed_kg": operating_costs / processed_kg if processed_kg > 0 else None,
        "opex_per_processed_t": operating_costs / (processed_kg / 1000) if processed_kg > 0 else None,
        "opex_per_sold_kg": operating_costs / sold_kg if sold_kg > 0 else None,
        "opex_per_sold_t": operating_costs / (sold_kg / 1000) if sold_kg > 0 else None,
        "cash_flow_table": financial["cash_flow_table"],
        "price_trace": _price_trace(result),
        "validation_status": _validation_summary(result),
        "calculation_trace": {
            "parameter_data_status": "Supuestos editables del escenario; no son mediciones certificadas ni cotizaciones verificadas.",
            "parameter_source": "scenario.parameters",
            "physical_inputs": {
                "area_ha": parameters["area_ha"],
                "tree_density_per_ha": parameters["tree_density_per_ha"],
                "yield_per_tree_kg_year": parameters["yield_per_tree_kg_year"],
                "annual_variability_pct": parameters["annual_variability_pct"],
                "collection_efficiency_pct": parameters["collection_efficiency_pct"],
                "collection_loss_pct": parameters["collection_loss_pct"],
                "receiving_capacity_t_per_day": parameters["receiving_capacity_t_per_day"],
                "processing_capacity_t_per_hour": parameters["processing_capacity_t_per_hour"],
                "hours_per_day": parameters["hours_per_day"],
                "operating_days": parameters["operating_days"],
                "machine_availability_pct": parameters["machine_availability_pct"],
                "industrial_loss_pct": parameters["industrial_loss_pct"],
                "seed_yield_pct": parameters["seed_yield_pct"],
                "flour_yield_pct": parameters["flour_yield_pct"],
                "byproduct_recovery_pct": parameters["byproduct_recovery_pct"],
            },
            "physical_results": {
                "unit": "kg/año",
                "potential_production_kg": production["potential_production_kg"],
                "recoverable_before_collection_losses_kg": production["recoverable_before_collection_losses_kg"],
                "collection_losses_kg": production["collection_losses_kg"],
                "collected_kg": production["collected_kg"],
                "processable_raw_kg": industrial["processable_raw_kg"],
                "unprocessed_raw_kg": industrial["unprocessed_raw_kg"],
                "mass_balance_difference_kg": industrial["mass_balance_difference_kg"],
                "products": {
                    key: {
                        "produced_kg": product_outputs[key],
                        "saleable_kg": commercial["products"][key]["saleable_kg"],
                        "sold_kg": product_sales[key],
                        "autoconsumption_kg": commercial["products"][key]["autoconsumption_kg"],
                        "inventory_kg": commercial["products"][key]["inventory_kg"],
                        "unallocated_kg": commercial["products"][key]["unallocated_kg"],
                    }
                    for key in PRODUCTS
                },
            },
            "cost_components": financial["cost_components_ars_year"],
            "financial_inputs": {
                "currency": project_currency,
                "period": "año",
                "harvest_cost_per_kg": parameters["harvest_cost_ars_per_kg"],
                "commercial_cost_pct": parameters["commercial_cost_pct"],
                "fixed_annual_cost_inputs": {
                    key: parameters[parameter_key]
                    for key, parameter_key in (
                        ("personnel", "personnel_cost_ars_year"),
                        ("energy", "energy_cost_ars_year"),
                        ("fuel", "fuel_cost_ars_year"),
                        ("maintenance", "maintenance_cost_ars_year"),
                        ("transport", "transport_cost_ars_year"),
                        ("inputs", "inputs_cost_ars_year"),
                        ("other", "other_cost_ars_year"),
                    )
                },
                "capex": parameters["capex_ars"],
                "working_capital": parameters["working_capital_ars"],
                "total_investment": financial["total_investment_ars"],
                "evaluation_years": parameters["evaluation_years"],
                "discount_rate_pct": parameters["discount_rate_pct"],
            },
            "formulae": {
                "revenue": "sum(kg vendidos por canal × precio equivalente en moneda del proyecto/kg)",
                "operating_costs": "costos fijos anuales + kg recolectados × costo de recolección/kg + ingresos × costo comercialización%",
                "ebitda": "ingresos anuales − OPEX anual",
                "fixed_volume_break_even": "(OPEX fijo anual + costo de recolección) / (1 − costo comercialización%)",
                "scale_break_even": "punto de equilibrio del motor original con margen de contribución del mix actual",
                "npv": "sum(flujo neto de cada año / (1 + tasa de descuento)^año)",
                "irr": "tasa que hace VAN=0 sobre los mismos flujos anuales mostrados",
                "payback": "inversión total / EBITDA anual positivo (recuperación simple)",
            },
        },
    }


def _validation_summary(result: dict[str, Any]) -> list[dict[str, str]]:
    statuses = []
    seen = set()
    for line in result["commercial"]["market_trace"]:
        if not line["included_in_projection"]:
            continue
        key = (line["status"], line["source"])
        if key in seen:
            continue
        seen.add(key)
        statuses.append({"status": line["status"], "source": line["source"]})
    return statuses or [{"status": "estimate", "source": "Sin precios incluidos en la proyección."}]


def _scaled_profile(profile: dict[str, Any], multiplier: float) -> dict[str, Any]:
    scaled = copy.deepcopy(profile)
    for line in scaled["lines"]:
        line["price_value"] *= multiplier
    return scaled


def _npv_at_rate(result: dict[str, Any], rate_pct: float) -> float:
    rate = rate_pct / 100
    return sum(
        row["net_cash_flow"] / ((1 + rate) ** row["year"])
        for row in result["financial"]["cash_flow_table"]
    )


def _threshold_for_metric(
    zero_result: dict[str, Any],
    reference_result: dict[str, Any],
    metric,
    target: float,
) -> float | None:
    at_zero = metric(zero_result)
    at_reference = metric(reference_result)
    slope = at_reference - at_zero
    if at_zero >= target:
        return 0.0
    if slope <= 0 or not math.isfinite(slope):
        return None
    multiplier = (target - at_zero) / slope
    return multiplier if math.isfinite(multiplier) and multiplier >= 0 else None


def price_thresholds(
    scenarios: list[dict[str, Any]], project_currency: str, target_rates: Any = None
) -> list[dict[str, Any]]:
    """Solve common product-price multipliers against the established financial outputs."""
    if project_currency != "USD":
        raise ValueError("Los umbrales de precios USD requieren un proyecto denominado en USD; no se aplica conversión implícita.")
    rates = _validated_target_rates([] if target_rates is None else target_rates)
    reports = []
    for scenario in scenarios:
        base_profile = scenario.get("commercial_profile") or default_commercial_profile(
            scenario["parameters"], project_currency
        )
        reference_profile = make_unit_hypothesis_profile(base_profile, project_currency, "t")
        zero_profile = _scaled_profile(reference_profile, 0)
        zero_result = simulate_commercial(scenario["parameters"], zero_profile, project_currency)
        reference_result = simulate_commercial(scenario["parameters"], reference_profile, project_currency)
        investment = reference_result["financial"]["total_investment_ars"]
        years = reference_result["parameters"]["evaluation_years"]
        discount_rate = reference_result["parameters"]["discount_rate_pct"]
        objectives = [
            (
                "EBITDA ≥ 0 / cubrir OPEX",
                None,
                lambda result: result["financial"]["ebitda_ars_year"],
                0.0,
            ),
            (
                "Recuperar inversión dentro del horizonte",
                None,
                lambda result: result["financial"]["ebitda_ars_year"],
                investment / years if years > 0 else math.inf,
            ),
            (
                "VAN ≥ 0 al descuento del proyecto",
                discount_rate,
                lambda result, rate=discount_rate: _npv_at_rate(result, rate),
                0.0,
            ),
        ]
        objectives.extend(
            (
                f"TIR objetivo {rate:g}%",
                rate,
                lambda result, target_rate=rate: _npv_at_rate(result, target_rate),
                0.0,
            )
            for rate in rates
        )
        thresholds = []
        max_reference_price = max(
            (line["price_value"] for line in reference_profile["lines"]), default=0.0
        )
        for target_name, target_rate, metric, target_value in objectives:
            multiplier = (
                _threshold_for_metric(zero_result, reference_result, metric, target_value)
                if math.isfinite(target_value)
                else None
            )
            availability_note = ""
            if investment <= 0 and target_name.startswith("Recuperar inversión"):
                multiplier = None
                availability_note = "No aplica: la inversión total debe ser positiva para definir payback."
            elif investment <= 0 and target_name.startswith("TIR objetivo"):
                multiplier = None
                availability_note = "TIR no definida: la inversión total debe ser positiva."
            if multiplier is not None and max_reference_price > 0:
                if multiplier > _MAX_PRICE / max_reference_price:
                    multiplier = None
            if multiplier is None and not availability_note:
                availability_note = "No alcanzable con este mix dentro del rango numérico del modelo."
            price_set = None
            if multiplier is not None:
                threshold_result = simulate_commercial(
                    scenario["parameters"], _scaled_profile(reference_profile, multiplier), project_currency
                )
                price_set = _price_summary(threshold_result)
            thresholds.append(
                {
                    "target": target_name,
                    "target_rate_pct": target_rate,
                    "price_multiplier": multiplier,
                    "prices": price_set,
                    "reference_basis": HYPOTHESIS_USD_PER_TONNE,
                    "reference_unit": "USD/t",
                    "validation_status": availability_note or "Umbral matemático sobre hipótesis; no es una cotización ni pronóstico.",
                }
            )
        reports.append(
            {
                "scenario_id": scenario["id"],
                "scenario_name": scenario["name"],
                "currency": project_currency,
                "discount_rate_pct": discount_rate,
                "evaluation_years": years,
                "thresholds": thresholds,
            }
        )
    return reports


def run_price_analysis(
    scenarios: list[dict[str, Any]],
    selected_scenario_id: str,
    project_currency: str,
    custom_cases: Any = None,
    target_rates: Any = None,
) -> dict[str, Any]:
    """Compare saved originals, unit hypotheses, and user-entered price combinations."""
    if project_currency != "USD":
        raise ValueError("El análisis de sensibilidad USD requiere un proyecto denominado en USD; no se aplica conversión implícita.")
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("El proyecto no tiene escenarios para analizar.")
    if not isinstance(selected_scenario_id, str):
        raise ValueError("Seleccioná un escenario base para las alternativas configurables.")
    source_scenarios = [scenario for scenario in scenarios if not scenario.get("price_analysis")]
    if not source_scenarios:
        source_scenarios = scenarios
    originals = [
        {
            **scenario,
            "commercial_profile": validate_commercial_profile(
                scenario.get("commercial_profile") or default_commercial_profile(scenario["parameters"], project_currency),
                project_currency,
            ),
        }
        for scenario in source_scenarios
    ]
    selected = next((scenario for scenario in scenarios if scenario["id"] == selected_scenario_id), None)
    if selected is None:
        raise ValueError("No se encontró el escenario base seleccionado.")
    selected = {
        **selected,
        "commercial_profile": validate_commercial_profile(
            selected.get("commercial_profile") or default_commercial_profile(selected["parameters"], project_currency),
            project_currency,
        ),
    }

    comparison = []
    for scenario in originals:
        base_profile = scenario["commercial_profile"]
        comparison.append(_comparison_row(scenario, base_profile, project_currency, "original", "Original · valores guardados"))
        comparison.append(
            _comparison_row(
                scenario,
                make_unit_hypothesis_profile(base_profile, project_currency, "t"),
                project_currency,
                "hypothesis_t",
                "Hipótesis · USD/t",
            )
        )
        comparison.append(
            _comparison_row(
                scenario,
                make_unit_hypothesis_profile(base_profile, project_currency, "kg"),
                project_currency,
                "hypothesis_kg",
                "Equivalente · USD/kg",
            )
        )

    if custom_cases is None:
        custom_cases = []
    if not isinstance(custom_cases, list) or len(custom_cases) > 20:
        raise ValueError("Ingresá hasta 20 combinaciones de precios personalizadas.")
    for index, case in enumerate(custom_cases, start=1):
        if not isinstance(case, dict):
            raise ValueError(f"La alternativa {index} debe ser un objeto.")
        name = case.get("name")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            raise ValueError(f"La alternativa {index} necesita un nombre de hasta 80 caracteres.")
        profile = make_price_profile(
            selected["commercial_profile"], case.get("prices"), project_currency,
            f"Alternativa configurable: {name.strip()}; estimación sin cotización validada.",
        )
        comparison.append(
            _comparison_row(selected, profile, project_currency, "custom", name.strip())
        )

    return {
        "project_currency": project_currency,
        "selected_scenario_id": selected["id"],
        "selected_scenario_name": selected["name"],
        "price_hypothesis_usd_per_tonne": HYPOTHESIS_USD_PER_TONNE,
        "comparison": comparison,
        "thresholds": price_thresholds(originals, project_currency, [] if target_rates is None else target_rates),
        "notes": [
            "La hipótesis compara USD 1.020/t de harina, USD 500/t de semillas y USD 120/t de subproductos con su equivalente exacto por kg.",
            "Los escenarios originales se leen sin alterarlos; las alternativas personalizadas conservan cantidades, canales, costos y disposición de producto.",
            "Las alternativas y los umbrales son hipótesis sin cotización validada. Los umbrales escalan conjuntamente los tres precios sobre la hipótesis USD/t.",
            "El costo unitario se informa tanto por kg/t de materia prima procesada como por kg/t de productos vendidos para evitar mezclar bases.",
            "Flujos antes de impuestos, intereses, inflación, cambios de precio/rendimiento, inversiones posteriores o valor residual, según el motor actual.",
        ],
    }