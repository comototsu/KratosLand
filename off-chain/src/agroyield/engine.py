"""Pure AgroYield calculations. No Cardano, network, or persistence dependency."""

from __future__ import annotations

import copy
import math
from typing import Any

from .economic_contract import convert_quantity


FIELD_SCHEMA = [
    {
        "key": "area_ha",
        "label": "Superficie productiva",
        "section": "Producción",
        "unit": "ha",
        "min": 0.01,
        "max": 1_000_000,
        "step": 1,
        "decimals": 2,
    },
    {
        "key": "tree_density_per_ha",
        "label": "Densidad de árboles",
        "section": "Producción",
        "unit": "árboles/ha",
        "min": 0,
        "max": 100_000,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "yield_per_tree_kg_year",
        "label": "Producción anual por árbol",
        "section": "Producción",
        "unit": "kg/árbol/año",
        "min": 0,
        "max": 100_000,
        "step": 0.1,
        "decimals": 2,
    },
    {
        "key": "campaign_days",
        "label": "Duración de campaña",
        "section": "Producción",
        "unit": "días",
        "min": 1,
        "max": 365,
        "step": 1,
        "decimals": 0,
    },
    {
        "key": "collection_efficiency_pct",
        "label": "Eficiencia de recolección",
        "section": "Producción",
        "unit": "%",
        "min": 0,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "manual_collection_pct",
        "label": "Recolección manual",
        "section": "Producción",
        "unit": "% del total",
        "min": 0,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "mechanized_collection_pct",
        "label": "Recolección mecanizada",
        "section": "Producción",
        "unit": "% del total",
        "min": 0,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "collection_loss_pct",
        "label": "Pérdidas de recolección",
        "section": "Producción",
        "unit": "% de lo recuperable",
        "min": 0,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "annual_variability_pct",
        "label": "Variación anual aplicada",
        "section": "Producción",
        "unit": "% vs. referencia",
        "min": -100,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "receiving_capacity_t_per_day",
        "label": "Capacidad de recepción",
        "section": "Industria",
        "unit": "t/día",
        "min": 0,
        "max": 100_000,
        "step": 0.1,
        "decimals": 2,
    },
    {
        "key": "processing_capacity_t_per_hour",
        "label": "Capacidad de procesamiento",
        "section": "Industria",
        "unit": "t/hora",
        "min": 0,
        "max": 100_000,
        "step": 0.1,
        "decimals": 2,
    },
    {
        "key": "hours_per_day",
        "label": "Horas de trabajo",
        "section": "Industria",
        "unit": "horas/día",
        "min": 0,
        "max": 24,
        "step": 0.5,
        "decimals": 1,
    },
    {
        "key": "operating_days",
        "label": "Días de operación por campaña",
        "section": "Industria",
        "unit": "días",
        "min": 0,
        "max": 365,
        "step": 1,
        "decimals": 0,
    },
    {
        "key": "seed_yield_pct",
        "label": "Rendimiento de semillas",
        "section": "Industria",
        "unit": "% tras pérdidas industriales",
        "min": 0,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "flour_yield_pct",
        "label": "Rendimiento de harina",
        "section": "Industria",
        "unit": "% de la fracción sin semillas",
        "min": 0,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "industrial_loss_pct",
        "label": "Pérdidas industriales",
        "section": "Industria",
        "unit": "% de materia prima procesada",
        "min": 0,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "byproduct_recovery_pct",
        "label": "Recuperación de subproductos",
        "section": "Industria",
        "unit": "% del remanente",
        "min": 0,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "storage_capacity_t",
        "label": "Capacidad de almacenamiento",
        "section": "Industria",
        "unit": "t de materia prima",
        "min": 0,
        "max": 1_000_000,
        "step": 1,
        "decimals": 2,
    },
    {
        "key": "machine_availability_pct",
        "label": "Disponibilidad de maquinaria",
        "section": "Industria",
        "unit": "%",
        "min": 0,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "flour_price",
        "label": "Precio de harina",
        "section": "Comercial",
        "unit": "USD/kg",
        "legacy_key": "flour_price_per_kg",
        "price_unit_key": "flour_price_unit",
        "min": 0,
        "max": 1_000_000,
        "step": 0.001,
        "decimals": 3,
    },
    {
        "key": "seed_price",
        "label": "Precio de semillas",
        "section": "Comercial",
        "unit": "USD/kg",
        "legacy_key": "seed_price_per_kg",
        "price_unit_key": "seed_price_unit",
        "min": 0,
        "max": 1_000_000,
        "step": 0.001,
        "decimals": 3,
    },
    {
        "key": "byproduct_price",
        "label": "Precio de subproductos",
        "section": "Comercial",
        "unit": "USD/kg",
        "legacy_key": "byproduct_price_per_kg",
        "price_unit_key": "byproduct_price_unit",
        "min": 0,
        "max": 1_000_000,
        "step": 0.001,
        "decimals": 3,
    },
    {
        "key": "flour_sales_pct",
        "label": "Harina efectivamente vendida",
        "section": "Comercial",
        "unit": "% de lo producido",
        "min": 0,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "seed_sales_pct",
        "label": "Semillas efectivamente vendidas",
        "section": "Comercial",
        "unit": "% de lo producido",
        "min": 0,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "byproduct_sales_pct",
        "label": "Subproductos efectivamente vendidos",
        "section": "Comercial",
        "unit": "% de lo producido",
        "min": 0,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
    {
        "key": "commercial_cost_pct",
        "label": "Costos de comercialización",
        "section": "Comercial",
        "unit": "% de ventas brutas",
        "min": 0,
        "max": 100,
        "step": 0.5,
        "decimals": 1,
    },
    {
        "key": "capex_ars",
        "label": "Inversión inicial (CAPEX)",
        "section": "Finanzas",
        "unit": "moneda del proyecto",
        "min": 0,
        "max": 1_000_000_000_000_000,
        "step": 100,
        "decimals": 0,
    },
    {
        "key": "working_capital_ars",
        "label": "Capital de trabajo",
        "section": "Finanzas",
        "unit": "moneda del proyecto",
        "min": 0,
        "max": 1_000_000_000_000_000,
        "step": 100,
        "decimals": 0,
    },
    {
        "key": "personnel_cost_ars_year",
        "label": "Personal de planta y administración",
        "section": "Finanzas",
        "unit": "moneda del proyecto/año",
        "min": 0,
        "max": 1_000_000_000_000_000,
        "step": 100,
        "decimals": 0,
    },
    {
        "key": "energy_cost_ars_year",
        "label": "Energía",
        "section": "Finanzas",
        "unit": "moneda del proyecto/año",
        "min": 0,
        "max": 1_000_000_000_000_000,
        "step": 100,
        "decimals": 0,
    },
    {
        "key": "fuel_cost_ars_year",
        "label": "Combustible",
        "section": "Finanzas",
        "unit": "moneda del proyecto/año",
        "min": 0,
        "max": 1_000_000_000_000_000,
        "step": 100,
        "decimals": 0,
    },
    {
        "key": "maintenance_cost_ars_year",
        "label": "Mantenimiento",
        "section": "Finanzas",
        "unit": "moneda del proyecto/año",
        "min": 0,
        "max": 1_000_000_000_000_000,
        "step": 100,
        "decimals": 0,
    },
    {
        "key": "transport_cost_ars_year",
        "label": "Transporte y logística",
        "section": "Finanzas",
        "unit": "moneda del proyecto/año",
        "min": 0,
        "max": 1_000_000_000_000_000,
        "step": 100,
        "decimals": 0,
    },
    {
        "key": "inputs_cost_ars_year",
        "label": "Insumos",
        "section": "Finanzas",
        "unit": "moneda del proyecto/año",
        "min": 0,
        "max": 1_000_000_000_000_000,
        "step": 100,
        "decimals": 0,
    },
    {
        "key": "other_cost_ars_year",
        "label": "Otros costos operativos",
        "section": "Finanzas",
        "unit": "moneda del proyecto/año",
        "min": 0,
        "max": 1_000_000_000_000_000,
        "step": 100_000,
        "decimals": 0,
    },
    {
        "key": "harvest_cost_ars_per_kg",
        "label": "Costo variable de recolección",
        "section": "Finanzas",
        "unit": "moneda del proyecto por unidad de tarifa",
        "price_unit_key": "collection_cost_unit",
        "min": 0,
        "max": 1_000_000,
        "step": 0.01,
        "decimals": 2,
    },
    {
        "key": "discount_rate_pct",
        "label": "Tasa de descuento",
        "section": "Finanzas",
        "unit": "% anual",
        "min": 0,
        "max": 100,
        "step": 0.5,
        "decimals": 1,
    },
    {
        "key": "evaluation_years",
        "label": "Plazo de evaluación",
        "section": "Finanzas",
        "unit": "años",
        "min": 1,
        "max": 50,
        "step": 1,
        "decimals": 0,
    },
    {
        "key": "external_financing_pct",
        "label": "Financiación externa prevista",
        "section": "Finanzas",
        "unit": "% de la inversión",
        "min": 0,
        "max": 100,
        "step": 1,
        "decimals": 1,
    },
]

DEFAULT_PARAMETERS: dict[str, int | float | str] = {
    "area_ha": 500,
    "tree_density_per_ha": 200,
    "yield_per_tree_kg_year": 8.5,
    "campaign_days": 90,
    "collection_efficiency_pct": 80,
    "manual_collection_pct": 65,
    "mechanized_collection_pct": 35,
    "collection_loss_pct": 5,
    "annual_variability_pct": 0,
    "receiving_capacity_t_per_day": 8,
    "processing_capacity_t_per_hour": 1,
    "hours_per_day": 8,
    "operating_days": 90,
    "seed_yield_pct": 10,
    "flour_yield_pct": 35,
    "industrial_loss_pct": 8,
    "byproduct_recovery_pct": 40,
    "storage_capacity_t": 150,
    "machine_availability_pct": 80,
    "flour_price": 1.2,
    "flour_price_unit": "kg",
    "seed_price": 0.5,
    "seed_price_unit": "kg",
    "byproduct_price": 0.12,
    "byproduct_price_unit": "kg",
    "flour_sales_pct": 70,
    "seed_sales_pct": 50,
    "byproduct_sales_pct": 40,
    "commercial_cost_pct": 5,
    "capex_ars": 120_000,
    "working_capital_ars": 25_000,
    "personnel_cost_ars_year": 22_000,
    "energy_cost_ars_year": 7_000,
    "fuel_cost_ars_year": 6_000,
    "maintenance_cost_ars_year": 5_000,
    "transport_cost_ars_year": 4_000,
    "inputs_cost_ars_year": 3_000,
    "other_cost_ars_year": 2_000,
    "harvest_cost_ars_per_kg": 0.045,
    "collection_cost_unit": "kg",
    "discount_rate_pct": 20,
    "evaluation_years": 10,
    "external_financing_pct": 60,
}

_INTEGER_FIELDS = {"campaign_days", "operating_days", "evaluation_years"}
_SCHEMA_BY_KEY = {field["key"]: field for field in FIELD_SCHEMA}
_PRICE_UNIT_KEYS = {
    field["key"]: field["price_unit_key"]
    for field in FIELD_SCHEMA
    if "price_unit_key" in field
}
_LEGACY_PRICE_FIELDS = {
    field["legacy_key"]: field["key"]
    for field in FIELD_SCHEMA
    if "legacy_key" in field
}


class SimulationValidationError(ValueError):
    """Raised when input parameters are invalid or incomplete."""


def validate_parameters(parameters: dict[str, Any]) -> dict[str, int | float | str]:
    if not isinstance(parameters, dict):
        raise SimulationValidationError("Los parámetros deben ser un objeto.")

    values = dict(parameters)
    for legacy_key, current_key in _LEGACY_PRICE_FIELDS.items():
        if legacy_key in values:
            if current_key in values:
                raise SimulationValidationError(
                    f"No combines el parámetro legado {legacy_key} con {current_key}."
                )
            values[current_key] = values.pop(legacy_key)
            values.setdefault(_PRICE_UNIT_KEYS[current_key], "kg")
    for unit_key in _PRICE_UNIT_KEYS.values():
        values.setdefault(unit_key, "kg")

    missing = sorted(set(DEFAULT_PARAMETERS) - set(values))
    unknown = sorted(set(values) - set(DEFAULT_PARAMETERS))
    if missing:
        raise SimulationValidationError(f"Faltan parámetros: {', '.join(missing)}.")
    if unknown:
        raise SimulationValidationError(f"Parámetros desconocidos: {', '.join(unknown)}.")

    normalized: dict[str, int | float | str] = {}
    for key, field in _SCHEMA_BY_KEY.items():
        value = values[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise SimulationValidationError(f"{field['label']}: ingresá un número válido.")
        number = float(value)
        if not math.isfinite(number):
            raise SimulationValidationError(f"{field['label']}: el número debe ser finito.")
        if number < field["min"] or number > field["max"]:
            raise SimulationValidationError(
                f"{field['label']}: el valor debe estar entre {field['min']} y {field['max']} {field['unit']}."
            )
        if key in _INTEGER_FIELDS and not number.is_integer():
            raise SimulationValidationError(f"{field['label']}: ingresá un número entero de días/años.")
        normalized[key] = int(number) if key in _INTEGER_FIELDS else number

    for unit_key in _PRICE_UNIT_KEYS.values():
        unit = values[unit_key]
        allowed_units = {"kg", "t", "jornada"} if unit_key == "collection_cost_unit" else {"kg", "t"}
        if not isinstance(unit, str) or unit not in allowed_units:
            allowed = ", ".join(sorted(allowed_units))
            label = "La unidad de recolección" if unit_key == "collection_cost_unit" else "La unidad del precio"
            raise SimulationValidationError(f"{label} ({unit_key}) debe ser una de estas opciones: {allowed}.")
        normalized[unit_key] = unit

    split = normalized["manual_collection_pct"] + normalized["mechanized_collection_pct"]
    if not math.isclose(split, 100, rel_tol=0.0, abs_tol=1e-9):
        raise SimulationValidationError("La recolección manual y mecanizada deben sumar 100%.")
    return normalized


def _ratio(numerator: float, denominator: float) -> float | None:
    if denominator <= 0:
        return None
    return numerator / denominator * 100


def _price_per_kg(price: float, unit: str) -> float:
    return price / 1000 if unit == "t" else price


def _revenue_for_sold_quantity(sold_kg: float, price: float, unit: str) -> float:
    return sold_kg * _price_per_kg(price, unit)


def _irr(investment: float, annual_cash_flow: float, years: int) -> float | None:
    if investment <= 0 or annual_cash_flow <= 0:
        return None
    scale = max(investment, annual_cash_flow)
    scaled_investment = investment / scale
    scaled_cash_flow = annual_cash_flow / scale

    def npv(rate: float) -> float:
        discount_factor = 1 / (1 + rate)
        return -scaled_investment + sum(
            scaled_cash_flow * discount_factor**year for year in range(1, years + 1)
        )

    low, high = -0.999999, 1.0
    if npv(low) < 0:
        return None
    while npv(high) > 0 and high < 1e308:
        high = min(high * 2 + 1, 1e308)
    if npv(high) > 0:
        return None
    for _ in range(100):
        middle = (low + high) / 2
        if npv(middle) > 0:
            low = middle
        else:
            high = middle
    return ((low + high) / 2) * 100


def simulate(parameters: dict[str, Any]) -> dict[str, Any]:
    """Run one annual scenario and return a JSON-serializable calculation report."""
    p = validate_parameters(parameters)
    trees = p["area_ha"] * p["tree_density_per_ha"]
    potential_kg = trees * p["yield_per_tree_kg_year"] * (1 + p["annual_variability_pct"] / 100)
    recoverable_kg = potential_kg * p["collection_efficiency_pct"] / 100
    collection_losses_kg = recoverable_kg * p["collection_loss_pct"] / 100
    collected_kg = recoverable_kg - collection_losses_kg
    campaign_days = p["campaign_days"]
    daily_collection_kg = collected_kg / campaign_days

    receiving_capacity_kg = p["receiving_capacity_t_per_day"] * p["operating_days"] * 1000
    nominal_processing_capacity_kg = (
        p["processing_capacity_t_per_hour"] * p["hours_per_day"] * p["operating_days"] * 1000
    )
    available_processing_capacity_kg = nominal_processing_capacity_kg * p["machine_availability_pct"] / 100
    processable_kg = min(collected_kg, receiving_capacity_kg, available_processing_capacity_kg)
    unprocessed_kg = max(0, collected_kg - processable_kg)
    storage_capacity_kg = p["storage_capacity_t"] * 1000
    storage_shortfall_kg = max(0, unprocessed_kg - storage_capacity_kg)

    industrial_losses_kg = processable_kg * p["industrial_loss_pct"] / 100
    after_industrial_loss_kg = processable_kg - industrial_losses_kg
    seeds_kg = after_industrial_loss_kg * p["seed_yield_pct"] / 100
    seedless_fraction_kg = after_industrial_loss_kg - seeds_kg
    flour_kg = seedless_fraction_kg * p["flour_yield_pct"] / 100
    unseparated_substrate_kg = seedless_fraction_kg - flour_kg
    byproducts_kg = unseparated_substrate_kg * p["byproduct_recovery_pct"] / 100
    residues_kg = unseparated_substrate_kg - byproducts_kg
    mass_balance_kg = (
        industrial_losses_kg + seeds_kg + flour_kg + byproducts_kg + residues_kg
    )

    flour_sold_kg = flour_kg * p["flour_sales_pct"] / 100
    seeds_sold_kg = seeds_kg * p["seed_sales_pct"] / 100
    byproducts_sold_kg = byproducts_kg * p["byproduct_sales_pct"] / 100
    product_rows = [
        ("flour", "Harina", flour_kg, flour_sold_kg, "flour_price"),
        ("seeds", "Semillas", seeds_kg, seeds_sold_kg, "seed_price"),
        ("byproducts", "Subproductos", byproducts_kg, byproducts_sold_kg, "byproduct_price"),
    ]
    revenue_breakdown = []
    revenue_by_product = {}
    for product_key, label, produced_kg, sold_kg, price_key in product_rows:
        price = p[price_key]
        unit = p[f"{price_key}_unit"]
        revenue_by_product[product_key] = _revenue_for_sold_quantity(sold_kg, price, unit)
        revenue_breakdown.append(
            {
                "product": label,
                "produced_kg": produced_kg,
                "sold_kg": sold_kg,
                "quantity_unit": "kg",
                "price_value": price,
                "price_unit": unit,
                "price_per_kg": _price_per_kg(price, unit),
                "revenue": revenue_by_product[product_key],
            }
        )
    flour_revenue = revenue_by_product["flour"]
    seeds_revenue = revenue_by_product["seeds"]
    byproducts_revenue = revenue_by_product["byproducts"]
    revenue = sum(revenue_by_product.values())

    collection_rate = p["harvest_cost_ars_per_kg"]
    collection_unit = p["collection_cost_unit"]
    if collection_unit == "jornada":
        harvest_cost = collection_rate * campaign_days
        collection_cost_trace = {
            "input_value": collection_rate,
            "input_unit": "project_currency/jornada",
            "normalized_rate_per_kg": None,
            "quantity_kg": collected_kg,
            "collection_days": campaign_days,
            "formula": "tarifa por jornada × días de campaña",
            "total": harvest_cost,
        }
    else:
        normalized_collection_rate = convert_quantity(
            collection_rate, f"USD/{collection_unit}", "USD/kg"
        )
        harvest_cost = collected_kg * normalized_collection_rate
        collection_cost_trace = {
            "input_value": collection_rate,
            "input_unit": f"project_currency/{collection_unit}",
            "normalized_rate_per_kg": normalized_collection_rate,
            "quantity_kg": collected_kg,
            "quantity_t": collected_kg / 1000,
            "collection_days": campaign_days,
            "formula": (
                "toneladas recolectadas × tarifa por tonelada"
                if collection_unit == "t"
                else "kg recolectados × tarifa por kg"
            ),
            "total": harvest_cost,
        }
    fixed_cost_components = {
        "personnel": p["personnel_cost_ars_year"],
        "energy": p["energy_cost_ars_year"],
        "fuel": p["fuel_cost_ars_year"],
        "maintenance": p["maintenance_cost_ars_year"],
        "transport": p["transport_cost_ars_year"],
        "inputs": p["inputs_cost_ars_year"],
        "other": p["other_cost_ars_year"],
    }
    fixed_costs = sum(fixed_cost_components.values())
    commercial_cost = revenue * p["commercial_cost_pct"] / 100
    operating_costs = fixed_costs + harvest_cost + commercial_cost
    ebitda = revenue - operating_costs
    gross_margin = revenue - harvest_cost - p["inputs_cost_ars_year"]
    investment = p["capex_ars"] + p["working_capital_ars"]
    external_funding = investment * p["external_financing_pct"] / 100
    equity_funding = investment - external_funding
    discount_rate = p["discount_rate_pct"] / 100
    cash_flow_table = []
    for year in range(p["evaluation_years"] + 1):
        initial_investment = p["capex_ars"] if year == 0 else 0
        working_capital_change = p["working_capital_ars"] if year == 0 else 0
        annual_revenue = 0 if year == 0 else revenue
        annual_operating_costs = 0 if year == 0 else operating_costs
        subsequent_investment = 0
        taxes = 0
        residual_value = 0
        net_cash_flow = (
            annual_revenue
            - annual_operating_costs
            - taxes
            - initial_investment
            - subsequent_investment
            - working_capital_change
            + residual_value
        )
        discount_factor = 1 / ((1 + discount_rate) ** year)
        cash_flow_table.append(
            {
                "year": year,
                "initial_investment": initial_investment,
                "subsequent_investment": subsequent_investment,
                "revenue": annual_revenue,
                "operating_costs": annual_operating_costs,
                "taxes": taxes,
                "working_capital_change": working_capital_change,
                "residual_value": residual_value,
                "net_cash_flow": net_cash_flow,
                "discount_factor": discount_factor,
                "present_value": net_cash_flow * discount_factor,
            }
        )
    cash_flows = [row["net_cash_flow"] for row in cash_flow_table]
    npv = sum(row["present_value"] for row in cash_flow_table)
    payback = investment / ebitda if investment > 0 and ebitda > 0 else None
    commercial_margin = 1 - p["commercial_cost_pct"] / 100
    contribution_margin = commercial_margin - harvest_cost / revenue if revenue > 0 else 0
    break_even_revenue = fixed_costs / contribution_margin if contribution_margin > 0 else None
    fixed_volume_break_even_revenue = (
        (fixed_costs + harvest_cost) / commercial_margin if commercial_margin > 0 else None
    )
    minimum_price_factor = (
        fixed_volume_break_even_revenue / revenue
        if fixed_volume_break_even_revenue is not None and revenue > 0 else None
    )
    maximum_collection_budget = revenue * commercial_margin - fixed_costs
    collection_basis_quantity = {
        "kg": collected_kg,
        "t": collected_kg / 1000,
        "jornada": campaign_days,
    }[collection_unit]
    maximum_collection_rate = (
        maximum_collection_budget / collection_basis_quantity if collection_basis_quantity > 0 else None
    )
    minimum_sales_pct = (
        fixed_volume_break_even_revenue / revenue * 100
        if fixed_volume_break_even_revenue is not None and revenue > 0 else None
    )

    bottlenecks = []
    if receiving_capacity_kg < collected_kg:
        bottlenecks.append("recepción")
    if available_processing_capacity_kg < collected_kg:
        bottlenecks.append("procesamiento")
    if storage_shortfall_kg > 0:
        bottlenecks.append("almacenamiento")

    return {
        "parameters": p,
        "production": {
            "estimated_trees": trees,
            "potential_production_kg": potential_kg,
            "recoverable_before_collection_losses_kg": recoverable_kg,
            "collection_losses_kg": collection_losses_kg,
            "collected_kg": collected_kg,
            "collected_tonnes": collected_kg / 1000,
            "daily_collection_kg": daily_collection_kg,
            "daily_collection_tonnes": daily_collection_kg / 1000,
            "manual_collection_kg": collected_kg * p["manual_collection_pct"] / 100,
            "mechanized_collection_kg": collected_kg * p["mechanized_collection_pct"] / 100,
            "manual_collection_tonnes_per_day": daily_collection_kg * p["manual_collection_pct"] / 1000,
            "mechanized_collection_tonnes_per_day": daily_collection_kg * p["mechanized_collection_pct"] / 1000,
        },
        "industrial": {
            "receiving_capacity_kg": receiving_capacity_kg,
            "nominal_processing_capacity_kg": nominal_processing_capacity_kg,
            "available_processing_capacity_kg": available_processing_capacity_kg,
            "required_processing_capacity_t_per_hour": (
                collected_kg
                / (
                    p["hours_per_day"]
                    * p["operating_days"]
                    * p["machine_availability_pct"]
                    / 100
                    * 1000
                )
                if p["hours_per_day"] > 0
                and p["operating_days"] > 0
                and p["machine_availability_pct"] > 0
                else None
            ),
            "processable_raw_kg": processable_kg,
            "unprocessed_raw_kg": unprocessed_kg,
            "storage_required_kg": unprocessed_kg,
            "storage_shortfall_kg": storage_shortfall_kg,
            "receiving_utilization_pct": _ratio(processable_kg, receiving_capacity_kg),
            "plant_utilization_pct": _ratio(processable_kg, available_processing_capacity_kg),
            "storage_utilization_pct": _ratio(unprocessed_kg, storage_capacity_kg),
            "flour_kg": flour_kg,
            "seeds_kg": seeds_kg,
            "byproducts_kg": byproducts_kg,
            "residues_kg": residues_kg,
            "industrial_losses_kg": industrial_losses_kg,
            "mass_balance_kg": mass_balance_kg,
            "mass_balance_difference_kg": processable_kg - mass_balance_kg,
            "bottlenecks": bottlenecks,
        },
        "commercial": {
            "flour_sold_kg": flour_sold_kg,
            "seeds_sold_kg": seeds_sold_kg,
            "byproducts_sold_kg": byproducts_sold_kg,
            "flour_revenue_ars": flour_revenue,
            "seeds_revenue_ars": seeds_revenue,
            "byproducts_revenue_ars": byproducts_revenue,
            "total_revenue_ars": revenue,
            "revenue_breakdown": revenue_breakdown,
        },
        "financial": {
            "fixed_cost_components_ars_year": fixed_cost_components,
            "fixed_operating_costs_ars_year": fixed_costs,
            "harvest_cost_ars_year": harvest_cost,
            "collection_cost_trace": collection_cost_trace,
            "commercial_cost_ars_year": commercial_cost,
            "cost_components_ars_year": {
                **fixed_cost_components,
                "harvest": harvest_cost,
                "commercial": commercial_cost,
            },
            "total_revenue_ars_year": revenue,
            "operating_costs_ars_year": operating_costs,
            "gross_margin_ars_year": gross_margin,
            "gross_margin_pct": _ratio(gross_margin, revenue),
            "ebitda_ars_year": ebitda,
            "ebitda_margin_pct": _ratio(ebitda, revenue),
            "total_investment_ars": investment,
            "external_funding_need_ars": external_funding,
            "equity_funding_need_ars": equity_funding,
            "break_even_revenue_ars_year": break_even_revenue,
            "break_even_sales_pct": _ratio(break_even_revenue, revenue) if break_even_revenue is not None else None,
            "break_even_revenue_fixed_volume_ars_year": fixed_volume_break_even_revenue,
            "minimum_price_factor_for_ebitda_zero": minimum_price_factor,
            "minimum_sales_volume_pct_for_ebitda_zero": minimum_sales_pct,
            "maximum_collection_cost_total_for_ebitda_zero": maximum_collection_budget,
            "maximum_collection_cost_per_input_unit_for_ebitda_zero": maximum_collection_rate,
            "npv_ars": npv,
            "irr_pct": _irr(investment, ebitda, p["evaluation_years"]),
            "payback_years": payback,
            "cash_flows_ars": cash_flows,
            "cash_flow_table": cash_flow_table,
        },
        "assumptions": [
            "Los valores de precios, costos, rendimientos y capacidades son supuestos demostrativos editables, no cotizaciones ni mediciones verificadas.",
            "Cada precio comercial indica si está expresado por kg o por tonelada; las ventas se calculan en kg y se convierten una sola vez.",
            "La tarifa de recolección conserva su importe y unidad de entrada; USD/t se normaliza a USD/kg una vez, y USD/jornada se multiplica por los días de campaña.",
            "La variación anual modifica la producción por árbol; el escenario repite ese nivel anual durante el plazo de evaluación.",
            "La eficiencia limita la fracción recuperable; las pérdidas de recolección se aplican después, sin duplicarlas.",
            "La capacidad procesable es el mínimo entre recolección, recepción y capacidad anual efectiva de planta.",
            "El balance industrial separa semillas, harina, subproductos recuperados, residuos y pérdidas industriales; las semillas no se consideran goma garrofín E410.",
            "El flujo es de proyecto, antes de impuestos, intereses y servicio de deuda; impuestos, inversiones posteriores y valor residual son cero, y no incluye recuperación final del capital de trabajo.",
            "La financiación externa es una necesidad estimada, no incluye intereses ni cambia el VAN/TIR del proyecto.",
            "El almacenamiento indica el espacio requerido para el excedente no procesado durante la campaña; no aumenta la capacidad anual de proceso.",
        ],
    }


def default_scenarios(area_ha: float = 500) -> list[dict[str, Any]]:
    base = copy.deepcopy(DEFAULT_PARAMETERS)
    base["area_ha"] = area_ha
    conservative = copy.deepcopy(base)
    conservative.update(
        {
            "yield_per_tree_kg_year": 6.8,
            "collection_efficiency_pct": 70,
            "machine_availability_pct": 60,
            "flour_price": 1020,
        }
    )
    optimistic = copy.deepcopy(base)
    optimistic.update(
        {
            "yield_per_tree_kg_year": 9.775,
            "collection_efficiency_pct": 90,
            "machine_availability_pct": 90,
            "flour_price": 1320,
        }
    )
    return [
        {"name": "Conservador", "parameters": conservative},
        {"name": "Base", "parameters": base},
        {"name": "Optimista", "parameters": optimistic},
    ]


def sensitivity(parameters: dict[str, Any]) -> list[dict[str, Any]]:
    """Evaluate a small, editable-parameter sensitivity set around a scenario."""
    base = validate_parameters(parameters)
    cases: list[tuple[str, dict[str, Any]]] = [("Actual", base)]

    if base["collection_cost_unit"] == "t":
        for rate in (300, 450, 700):
            collection_case = copy.deepcopy(base)
            collection_case["harvest_cost_ars_per_kg"] = rate
            cases.append((f"Recolección {rate} {base['collection_cost_unit']}", collection_case))

    lower_yield = copy.deepcopy(base)
    lower_yield["yield_per_tree_kg_year"] *= 0.8
    cases.append(("Producción por árbol −20%", lower_yield))

    higher_yield = copy.deepcopy(base)
    higher_yield["yield_per_tree_kg_year"] *= 1.2
    cases.append(("Producción por árbol +20%", higher_yield))

    if base["collection_cost_unit"] != "t":
        higher_harvest_cost = copy.deepcopy(base)
        higher_harvest_cost["harvest_cost_ars_per_kg"] *= 1.2
        cases.append(("Costo de recolección +20%", higher_harvest_cost))

    lower_flour_price = copy.deepcopy(base)
    lower_flour_price["flour_price"] *= 0.85
    cases.append(("Precio harina −15%", lower_flour_price))

    higher_flour_price = copy.deepcopy(base)
    higher_flour_price["flour_price"] *= 1.15
    cases.append(("Precio harina +15%", higher_flour_price))

    if not math.isclose(base["machine_availability_pct"], 60):
        lower_availability = copy.deepcopy(base)
        lower_availability["machine_availability_pct"] = 60
        cases.append(("Disponibilidad de planta 60%", lower_availability))

    if base["mechanized_collection_pct"] < 100:
        more_mechanized = copy.deepcopy(base)
        more_mechanized["mechanized_collection_pct"] = min(100, base["mechanized_collection_pct"] + 20)
        more_mechanized["manual_collection_pct"] = 100 - more_mechanized["mechanized_collection_pct"]
        cases.append(("Mecanización +20 puntos", more_mechanized))

    if base["transport_cost_ars_year"] > 0:
        higher_logistics = copy.deepcopy(base)
        higher_logistics["transport_cost_ars_year"] *= 1.2
        cases.append(("Logística +20%", higher_logistics))

    base_result = simulate(base)
    rows = []
    for label, case in cases:
        result = simulate(case)
        production = result["production"]
        industrial = result["industrial"]
        financial = result["financial"]
        applied = result["parameters"]
        if label == "Disponibilidad de planta 60%":
            if math.isclose(applied["machine_availability_pct"], base["machine_availability_pct"]):
                note = "Sin cambio respecto de la base: ambos escenarios usan 60% de disponibilidad."
            elif industrial["processable_raw_kg"] == base_result["industrial"]["processable_raw_kg"]:
                note = "La disponibilidad cambia, pero no limita el volumen procesado en estos parámetros."
            else:
                note = "La disponibilidad cambia la capacidad efectiva; el volumen recolectado no cambia."
        elif label == "Mecanización +20 puntos":
            note = (
                "La mezcla cambia, pero este simulador simple aplica una tarifa común por tonelada y no calcula "
                "costos distintos por modalidad. Para productividad, cuadrillas y costos de maquinaria usá "
                "Plan AgroFi → Presupuesto paramétrico."
            )
        else:
            note = ""
        rows.append(
            {
                "case": label,
                "production_kg": production["potential_production_kg"],
                "collected_tonnes": production["collected_tonnes"],
                "flour_kg": industrial["flour_kg"],
                "revenue_ars": result["commercial"]["total_revenue_ars"],
                "ebitda_ars": financial["ebitda_ars_year"],
                "npv_ars": financial["npv_ars"],
                "irr_pct": financial["irr_pct"],
                "bottlenecks": industrial["bottlenecks"],
                "applied_parameters": {
                    key: applied[key]
                    for key in (
                        "yield_per_tree_kg_year",
                        "machine_availability_pct",
                        "manual_collection_pct",
                        "mechanized_collection_pct",
                        "harvest_cost_ars_per_kg",
                        "collection_cost_unit",
                        "transport_cost_ars_year",
                    )
                },
                "parameter_changes": {
                    key: applied[key] - base[key]
                    for key in (
                        "yield_per_tree_kg_year",
                        "machine_availability_pct",
                        "manual_collection_pct",
                        "mechanized_collection_pct",
                        "harvest_cost_ars_per_kg",
                        "transport_cost_ars_year",
                    )
                },
                "production_detail": {
                    "processable_tonnes": industrial["processable_raw_kg"] / 1000,
                    "manual_collection_tonnes": production["manual_collection_kg"] / 1000,
                    "mechanized_collection_tonnes": production["mechanized_collection_kg"] / 1000,
                    "seeds_tonnes": industrial["seeds_kg"] / 1000,
                    "byproducts_tonnes": industrial["byproducts_kg"] / 1000,
                },
                "cost_breakdown": {
                    "fixed_annual": financial["fixed_operating_costs_ars_year"],
                    "harvest": financial["harvest_cost_ars_year"],
                    "commercial": financial["commercial_cost_ars_year"],
                    "transport": financial["cost_components_ars_year"]["transport"],
                },
                "collection_cost_trace": financial["collection_cost_trace"],
                "mechanization_economics_modelled": False,
                "note": note,
            }
        )
    return rows