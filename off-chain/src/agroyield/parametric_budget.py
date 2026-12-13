"""Scenario-specific, traceable operating and investment cost calculations."""

from __future__ import annotations

import copy
import math
from typing import Any


_STATUSES = {"Pendiente", "Estimado", "Cotizado", "Validado"}
_EMPLOYMENT_TYPES = {"Permanente", "Estacional"}
_ENERGY_BASIS = {"processed", "collected", "flour", "seeds"}
_INVESTMENT_CATEGORIES = {
    "Terreno (solo operación real)", "Construcción", "Maquinaria", "Instalaciones",
    "Equipamiento", "Capital de trabajo inicial", "Otro",
}
_PERSONNEL_ROLES = (
    ("management", "Dirección y administración", "Permanente"),
    ("technical", "Responsable técnico", "Permanente"),
    ("forest-survey", "Relevamiento forestal", "Estacional"),
    ("harvesting", "Cuadrilla de recolección", "Estacional"),
    ("drivers", "Choferes y logística", "Estacional"),
    ("plant-operators", "Operadores de maquinaria", "Permanente"),
    ("industrial", "Operarios industriales", "Estacional"),
    ("maintenance", "Mantenimiento", "Permanente"),
    ("quality", "Control de calidad", "Permanente"),
    ("warehouse", "Depósito", "Estacional"),
    ("packaging", "Envasado", "Estacional"),
    ("commercial", "Comercialización", "Permanente"),
)


def _trace() -> dict[str, Any]:
    return {"source": "", "date": "", "status": "Pendiente"}


def default_cost_model() -> dict[str, Any]:
    return {
        "personnel": [
            {
                "id": role_id,
                "role": role,
                "employment_type": employment_type,
                "quantity": None,
                "hours_per_week": None,
                "monthly_salary_usd": None,
                "social_charges_pct": None,
                "months_per_year": None,
                **_trace(),
            }
            for role_id, role, employment_type in _PERSONNEL_ROLES
        ],
        "energy": {"tariff_usd_per_kwh": None, "equipment": [], "reviewed": False, **_trace()},
        "fuel": {"equipment": [], "reviewed": False, **_trace()},
        "collection": {
            "method": "",
            "cost_usd_per_tonne": None,
            "cost_usd_per_day": None,
            "crew_count": None,
            "productivity_t_per_worker_day": None,
            "hours_per_worker_day": None,
            "unproductive_time_pct": None,
            "productivity_kg_per_worker_hour": None,
            "daily_cost_usd_per_worker": None,
            "tools_cost_usd_per_worker_day": None,
            "supervision_pct": None,
            "manual_share_pct": None,
            "mechanized_share_pct": None,
            "mechanized_cost_usd_per_tonne": None,
            "distance_to_collection_km": None,
            **_trace(),
        },
        "transport": {
            "method": "",
            "distance_km": None,
            "vehicle_capacity_t": None,
            "rate_usd_per_tonne_km": None,
            "rate_usd_per_vehicle_km": None,
            "return_trip": None,
            **_trace(),
        },
        "industrial": {
            "maintenance_usd_per_year": None,
            "inputs_usd_per_processed_tonne": None,
            "packaging_usd_per_sold_kg": None,
            "other_opex_usd_per_year": None,
            "working_capital_months": None,
            **_trace(),
        },
        "investments": [],
        "investment_reviewed": False,
        "financial": {"discount_rate_pct": None, "evaluation_years": None, **_trace()},
    }


def _number(value: Any, label: str, *, minimum: float = 0, maximum: float = 1_000_000_000_000,
            nullable: bool = True, integer: bool = False) -> float | int | None:
    if value is None and nullable:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label}: ingresá un número finito." )
    if value < minimum or value > maximum:
        raise ValueError(f"{label}: el valor debe estar entre {minimum:g} y {maximum:g}.")
    if integer and not float(value).is_integer():
        raise ValueError(f"{label}: debe ser un número entero.")
    return int(value) if integer else float(value)


def _text(value: Any, label: str, maximum: int = 240, *, required: bool = False) -> str:
    if not isinstance(value, str) or len(value) > maximum or (required and not value.strip()):
        raise ValueError(f"{label}: texto requerido de hasta {maximum} caracteres.")
    return value.strip()


def _trace_fields(row: dict[str, Any], label: str) -> None:
    row["source"] = _text(row.get("source", ""), f"{label} · fuente", 500)
    row["date"] = _text(row.get("date", ""), f"{label} · fecha", 40)
    status = _text(row.get("status", "Pendiente"), f"{label} · estado", 30, required=True)
    if status not in _STATUSES:
        raise ValueError(f"{label}: el estado debe ser Pendiente, Estimado, Cotizado o Validado.")
    row["status"] = status


def _merge_section(value: Any, defaults: dict[str, Any], label: str) -> dict[str, Any]:
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise ValueError(f"{label}: los datos deben ser un objeto.")
    result = copy.deepcopy(defaults)
    result.update(copy.deepcopy(value))
    return result


def validate_cost_model(value: Any) -> dict[str, Any]:
    defaults = default_cost_model()
    model = _merge_section(value, defaults, "Presupuesto paramétrico")
    if set(model) != set(defaults):
        raise ValueError("El modelo paramétrico contiene campos desconocidos.")

    personnel = model["personnel"]
    if not isinstance(personnel, list) or len(personnel) > 500:
        raise ValueError("Personal: debe ser una lista de hasta 500 funciones.")
    role_ids: set[str] = set()
    for role in personnel:
        if not isinstance(role, dict):
            raise ValueError("Cada persona/función debe ser un objeto.")
        role_id = _text(role.get("id"), "Personal · identificador", 64, required=True)
        if role_id in role_ids:
            raise ValueError("Personal: los identificadores de función deben ser únicos.")
        role_ids.add(role_id)
        role["id"] = role_id
        role["role"] = _text(role.get("role"), "Personal · función", 160, required=True)
        role["employment_type"] = _text(role.get("employment_type"), "Personal · modalidad", 30, required=True)
        if role["employment_type"] not in _EMPLOYMENT_TYPES:
            raise ValueError("Personal: la modalidad debe ser Permanente o Estacional.")
        role["quantity"] = _number(role.get("quantity"), "Personal · cantidad", maximum=100_000, integer=True)
        role["hours_per_week"] = _number(role.get("hours_per_week"), "Personal · horas semanales", maximum=168)
        role["monthly_salary_usd"] = _number(role.get("monthly_salary_usd"), "Personal · sueldo USD/persona/mes")
        role["social_charges_pct"] = _number(role.get("social_charges_pct"), "Personal · cargas sociales (%)", maximum=300)
        role["months_per_year"] = _number(role.get("months_per_year"), "Personal · meses/año", maximum=12, integer=True)
        _trace_fields(role, f"Personal · {role['role']}")

    energy = _merge_section(model["energy"], defaults["energy"], "Energía")
    _trace_fields(energy, "Energía · tarifa")
    energy["tariff_usd_per_kwh"] = _number(energy.get("tariff_usd_per_kwh"), "Tarifa eléctrica USD/kWh")
    if not isinstance(energy.get("reviewed"), bool):
        raise ValueError("Energía: indicá si la revisión de consumos fue completada.")
    equipment = energy.get("equipment")
    if not isinstance(equipment, list) or len(equipment) > 500:
        raise ValueError("Energía: los equipos deben ser una lista de hasta 500 elementos.")
    energy_ids: set[str] = set()
    for item in equipment:
        if not isinstance(item, dict):
            raise ValueError("Energía: cada equipo debe ser un objeto.")
        item["id"] = _text(item.get("id"), "Energía · identificador", 64, required=True)
        if item["id"] in energy_ids:
            raise ValueError("Energía: los identificadores de equipo deben ser únicos.")
        energy_ids.add(item["id"])
        item["name"] = _text(item.get("name"), "Energía · equipo", 160, required=True)
        item["quantity"] = _number(item.get("quantity"), f"Energía · {item['name']} · cantidad", maximum=100_000, integer=True)
        for key, label, maximum in (
            ("power_kw", "potencia kW", 1_000_000), ("load_factor_pct", "factor de carga (%)", 100),
            ("hours_per_day", "horas/día", 24), ("days_per_year", "días/año", 366),
            ("energy_kwh_per_t", "consumo específico kWh/t", 1_000_000),
        ):
            item[key] = _number(item.get(key), f"Energía · {item['name']} · {label}", maximum=maximum)
        basis = item.get("throughput_basis", "processed")
        if basis not in _ENERGY_BASIS:
            raise ValueError("Energía: la base de consumo específico debe ser processed, collected, flour o seeds.")
        item["throughput_basis"] = basis
        if item["energy_kwh_per_t"] is not None and any(
            item[key] is not None for key in ("power_kw", "load_factor_pct", "hours_per_day", "days_per_year")
        ):
            raise ValueError(f"Energía · {item['name']}: usá consumo kWh/t o potencia y horas, no ambos.")
        _trace_fields(item, f"Energía · {item['name']}")
    model["energy"] = energy

    fuel = _merge_section(model["fuel"], defaults["fuel"], "Combustible")
    _trace_fields(fuel, "Combustible")
    if not isinstance(fuel.get("reviewed"), bool):
        raise ValueError("Combustible: indicá si la revisión de consumos fue completada.")
    fuel_items = fuel.get("equipment")
    if not isinstance(fuel_items, list) or len(fuel_items) > 500:
        raise ValueError("Combustible: los equipos deben ser una lista de hasta 500 elementos.")
    fuel_ids: set[str] = set()
    for item in fuel_items:
        if not isinstance(item, dict):
            raise ValueError("Combustible: cada equipo debe ser un objeto.")
        item["id"] = _text(item.get("id"), "Combustible · identificador", 64, required=True)
        if item["id"] in fuel_ids:
            raise ValueError("Combustible: los identificadores de equipo deben ser únicos.")
        fuel_ids.add(item["id"])
        item["name"] = _text(item.get("name"), "Combustible · maquinaria", 160, required=True)
        item["quantity"] = _number(item.get("quantity"), f"Combustible · {item['name']} · cantidad", maximum=100_000, integer=True)
        item["liters_per_hour"] = _number(item.get("liters_per_hour"), f"Combustible · {item['name']} · L/h", maximum=1_000_000)
        item["hours_per_year"] = _number(item.get("hours_per_year"), f"Combustible · {item['name']} · h/año", maximum=100_000_000)
        item["price_usd_per_liter"] = _number(item.get("price_usd_per_liter"), f"Combustible · {item['name']} · USD/L")
        _trace_fields(item, f"Combustible · {item['name']}")
    model["fuel"] = fuel

    collection = _merge_section(model["collection"], defaults["collection"], "Recolección")
    _trace_fields(collection, "Recolección")
    if collection.get("method") not in {"", "per_tonne", "per_day", "crew"}:
        raise ValueError("Recolección: método inválido.")
    for key, label, maximum in (
        ("cost_usd_per_tonne", "USD/t", 1_000_000_000), ("cost_usd_per_day", "USD/jornada", 1_000_000_000),
        ("crew_count", "cantidad de recolectores", 100_000),
        ("productivity_t_per_worker_day", "rendimiento t/persona/jornada", 1_000_000),
        ("hours_per_worker_day", "horas programadas por persona/jornada", 24),
        ("unproductive_time_pct", "tiempo improductivo (%)", 99.99),
        ("productivity_kg_per_worker_hour", "rendimiento kg/persona/hora", 1_000_000),
        ("daily_cost_usd_per_worker", "costo USD/persona/jornada", 1_000_000_000),
        ("tools_cost_usd_per_worker_day", "herramientas USD/persona/jornada", 1_000_000_000),
        ("supervision_pct", "supervisión sobre mano de obra (%)", 100),
        ("manual_share_pct", "recolección manual (%)", 100),
        ("mechanized_share_pct", "recolección mecanizada (%)", 100),
        ("mechanized_cost_usd_per_tonne", "servicio mecanizado USD/t", 1_000_000_000),
        ("distance_to_collection_km", "distancia de acarreo (km)", 100_000),
    ):
        collection[key] = _number(collection.get(key), f"Recolección · {label}", maximum=maximum, integer=key == "crew_count")
    manual = collection["manual_share_pct"]
    mechanized = collection["mechanized_share_pct"]
    if (manual is None) != (mechanized is None):
        raise ValueError("Recolección: ingresá los porcentajes manual y mecanizado juntos.")
    if manual is not None and not math.isclose(manual + mechanized, 100, rel_tol=0.0, abs_tol=1e-8):
        raise ValueError("Recolección: manual y mecanizada deben sumar 100%.")
    if collection["method"] == "crew":
        hourly_inputs = (collection["hours_per_worker_day"], collection["unproductive_time_pct"], collection["productivity_kg_per_worker_hour"])
        has_hourly_input = any(value is not None for value in hourly_inputs)
        if has_hourly_input and not all(value is not None for value in hourly_inputs):
            raise ValueError("Recolección: para productividad horaria completá horas programadas, tiempo improductivo y kg/persona/hora.")
        if has_hourly_input and collection["productivity_t_per_worker_day"] is not None:
            raise ValueError("Recolección: elegí productividad por persona/jornada o productividad horaria, no ambas.")
        if collection["productivity_kg_per_worker_hour"] is not None and collection["hours_per_worker_day"] * (1 - collection["unproductive_time_pct"] / 100) <= 0:
            raise ValueError("Recolección: las horas efectivas deben ser mayores que cero.")
    if collection["method"] and manual is None:
        raise ValueError("Recolección: configurá los porcentajes manual y mecanizado.")
    model["collection"] = collection

    transport = _merge_section(model["transport"], defaults["transport"], "Transporte")
    _trace_fields(transport, "Transporte")
    if transport.get("method") not in {"", "none", "per_tonne_km", "per_vehicle_km"}:
        raise ValueError("Transporte: método inválido.")
    transport["distance_km"] = _number(transport.get("distance_km"), "Transporte · distancia km", maximum=100_000)
    transport["vehicle_capacity_t"] = _number(transport.get("vehicle_capacity_t"), "Transporte · capacidad del vehículo t", maximum=1_000_000)
    transport["rate_usd_per_tonne_km"] = _number(transport.get("rate_usd_per_tonne_km"), "Transporte · tarifa USD/t·km", maximum=1_000_000_000)
    transport["rate_usd_per_vehicle_km"] = _number(transport.get("rate_usd_per_vehicle_km"), "Transporte · tarifa USD/vehículo·km", maximum=1_000_000_000)
    if transport.get("return_trip") is not None and not isinstance(transport["return_trip"], bool):
        raise ValueError("Transporte: el indicador de viaje de regreso debe ser booleano.")
    model["transport"] = transport

    industrial = _merge_section(model["industrial"], defaults["industrial"], "Costos industriales")
    _trace_fields(industrial, "Costos industriales")
    for key, label, maximum in (
        ("maintenance_usd_per_year", "mantenimiento USD/año", 1_000_000_000_000),
        ("inputs_usd_per_processed_tonne", "insumos USD/t procesada", 1_000_000_000),
        ("packaging_usd_per_sold_kg", "envases USD/kg vendido", 1_000_000_000),
        ("other_opex_usd_per_year", "otros costos USD/año", 1_000_000_000_000),
        ("working_capital_months", "meses de capital de trabajo", 24),
    ):
        industrial[key] = _number(industrial.get(key), f"Industria · {label}", maximum=maximum)
    model["industrial"] = industrial

    investments = model["investments"]
    if not isinstance(investments, list) or len(investments) > 1000:
        raise ValueError("Inversiones: debe ser una lista de hasta 1.000 conceptos.")
    investment_ids: set[str] = set()
    for item in investments:
        if not isinstance(item, dict):
            raise ValueError("Cada inversión debe ser un objeto.")
        item["id"] = _text(item.get("id"), "Inversión · identificador", 64, required=True)
        if item["id"] in investment_ids:
            raise ValueError("Inversiones: los identificadores deben ser únicos.")
        investment_ids.add(item["id"])
        item["name"] = _text(item.get("name"), "Inversión · concepto", 160, required=True)
        if item.get("category") not in _INVESTMENT_CATEGORIES:
            raise ValueError("Inversión: elegí una categoría válida.")
        item["quantity"] = _number(item.get("quantity"), f"Inversión · {item['name']} · cantidad", maximum=1_000_000_000)
        item["unit"] = _text(item.get("unit"), f"Inversión · {item['name']} · unidad", 40, required=True)
        item["unit_cost_usd"] = _number(item.get("unit_cost_usd"), f"Inversión · {item['name']} · costo unitario USD")
        _trace_fields(item, f"Inversión · {item['name']}")
    if not isinstance(model.get("investment_reviewed"), bool):
        raise ValueError("Inversiones: indicá si el alcance de CAPEX fue revisado.")

    financial = _merge_section(model["financial"], defaults["financial"], "Evaluación financiera")
    _trace_fields(financial, "Evaluación financiera")
    financial["discount_rate_pct"] = _number(financial.get("discount_rate_pct"), "Tasa de descuento (%)", maximum=1000)
    financial["evaluation_years"] = _number(financial.get("evaluation_years"), "Horizonte de evaluación (años)", minimum=1, maximum=100, integer=True)
    model["financial"] = financial

    from .economic_contract import validate_economic_record

    def check_contract_record(name: str, amount: Any, unit: str, period: str) -> None:
        validate_economic_record({
            "id": f"plan-validation:{name}", "category": "budget", "name": name, "value": amount,
            "unit": unit, "currency": "USD", "period": period, "scope": "Plan AgroFi",
            "source": "", "reference_date": "", "status": "pending",
            "includes": [], "excludes": [], "notes": "Validación de unidad y dimensión del parámetro.",
        })

    for role in personnel:
        check_contract_record(f"salary:{role['id']}", role["monthly_salary_usd"], "USD/person-month", "month")
        check_contract_record(f"charges:{role['id']}", role["social_charges_pct"], "%", "year")
    check_contract_record("energy:tariff", energy["tariff_usd_per_kwh"], "USD/kWh", "transaction")
    for item in energy["equipment"]:
        check_contract_record(f"energy-power:{item['id']}", item["power_kw"], "kW", "hour")
        check_contract_record(f"energy-specific:{item['id']}", item["energy_kwh_per_t"], "kWh/t", "transaction")
    for item in fuel["equipment"]:
        check_contract_record(f"fuel-price:{item['id']}", item["price_usd_per_liter"], "USD/L", "transaction")
        check_contract_record(f"fuel-rate:{item['id']}", item["liters_per_hour"], "L/h", "hour")
    for key, unit, period in (
        ("cost_usd_per_tonne", "USD/t", "transaction"), ("cost_usd_per_day", "USD/day", "day"),
        ("daily_cost_usd_per_worker", "USD/person-day", "day"),
        ("hours_per_worker_day", "h", "day"), ("unproductive_time_pct", "%", "day"),
        ("productivity_kg_per_worker_hour", "kg/person-hour", "hour"),
        ("tools_cost_usd_per_worker_day", "USD/person-day", "day"),
        ("supervision_pct", "%", "day"),
        ("mechanized_cost_usd_per_tonne", "USD/t", "transaction"),
    ):
        check_contract_record(f"collection:{key}", collection[key], unit, period)
    for key, unit in (("rate_usd_per_tonne_km", "USD/t·km"), ("rate_usd_per_vehicle_km", "USD/vehicle-km")):
        check_contract_record(f"transport:{key}", transport[key], unit, "transaction")
    for key, unit, period in (
        ("maintenance_usd_per_year", "USD/year", "year"),
        ("inputs_usd_per_processed_tonne", "USD/t", "transaction"),
        ("packaging_usd_per_sold_kg", "USD/kg", "transaction"),
        ("other_opex_usd_per_year", "USD/year", "year"),
    ):
        check_contract_record(f"industrial:{key}", industrial[key], unit, period)
    for item in investments:
        check_contract_record(f"investment:{item['id']}", item["unit_cost_usd"], "USD/unit", "one_time")
    check_contract_record("finance:discount-rate", financial["discount_rate_pct"], "%", "year")
    check_contract_record("finance:horizon", financial["evaluation_years"], "year", "lifetime")
    return model


def _irr(cash_flows: list[float]) -> float | None:
    if not cash_flows or not any(value < 0 for value in cash_flows) or not any(value > 0 for value in cash_flows):
        return None

    def npv(rate: float) -> float:
        return sum(value / (1 + rate) ** year for year, value in enumerate(cash_flows))

    low, high = -0.999999, 10.0
    low_value, high_value = npv(low), npv(high)
    if low_value * high_value > 0:
        return None
    for _ in range(160):
        middle = (low + high) / 2
        middle_value = npv(middle)
        if abs(middle_value) < 1e-8:
            return middle * 100
        if low_value * middle_value <= 0:
            high, high_value = middle, middle_value
        else:
            low, low_value = middle, middle_value
    return ((low + high) / 2) * 100


def _annual_costs(model: dict[str, Any], operation: dict[str, Any]) -> dict[str, Any]:
    personnel_rows = []
    personnel_total = 0.0
    personnel_complete = True
    for role in model["personnel"]:
        quantity = role["quantity"]
        complete = quantity is not None
        if quantity and quantity > 0:
            complete = complete and all(
                role[key] is not None
                for key in ("months_per_year", "monthly_salary_usd", "social_charges_pct")
            )
        annual = None
        if complete:
            annual = (
                quantity * role["monthly_salary_usd"] * role["months_per_year"] * (1 + role["social_charges_pct"] / 100)
                if quantity and quantity > 0 else 0.0
            )
            personnel_total += annual
        else:
            personnel_complete = False
        personnel_rows.append({**role, "annual_cost_usd": annual, "cost_complete": complete})

    energy = model["energy"]
    energy_kwh = 0.0
    energy_complete = energy["reviewed"]
    energy_rows = []
    for item in energy["equipment"]:
        qty = item["quantity"]
        complete = qty is not None
        consumption = None
        if qty and qty > 0:
            if item["energy_kwh_per_t"] is not None:
                basis = {
                    "processed": operation.get("processed_t"), "collected": operation.get("collected_t"),
                    "flour": operation.get("flour_t"), "seeds": operation.get("seeds_t"),
                }[item["throughput_basis"]]
                complete = complete and basis is not None
                consumption = item["energy_kwh_per_t"] * basis if complete else None
            else:
                complete = complete and all(item[key] is not None for key in ("power_kw", "load_factor_pct", "hours_per_day", "days_per_year"))
                if complete:
                    consumption = qty * item["power_kw"] * item["load_factor_pct"] / 100 * item["hours_per_day"] * item["days_per_year"]
            complete = complete and (consumption == 0 or energy["tariff_usd_per_kwh"] is not None)
        elif qty == 0:
            consumption = 0.0
        if consumption is not None:
            energy_kwh += consumption
        if not complete:
            energy_complete = False
        energy_rows.append({**item, "consumption_kwh_year": consumption, "cost_complete": complete})
    energy_known_cost = (
        energy_kwh * energy["tariff_usd_per_kwh"]
        if energy["tariff_usd_per_kwh"] is not None
        else (0.0 if energy_kwh == 0 else None)
    )
    energy_cost = energy_known_cost if energy_complete else None

    fuel = model["fuel"]
    fuel_liters = 0.0
    fuel_complete = fuel["reviewed"]
    fuel_rows = []
    for item in fuel["equipment"]:
        qty = item["quantity"]
        complete = qty is not None
        consumption = None
        if qty and qty > 0:
            complete = complete and all(item[key] is not None for key in ("liters_per_hour", "hours_per_year", "price_usd_per_liter"))
            if complete:
                consumption = qty * item["liters_per_hour"] * item["hours_per_year"]
        elif qty == 0:
            consumption = 0.0
        if consumption is not None:
            fuel_liters += consumption
        if not complete:
            fuel_complete = False
        line_cost = (
            consumption * item["price_usd_per_liter"]
            if consumption is not None and item["price_usd_per_liter"] is not None
            else (0.0 if qty == 0 else None)
        )
        fuel_rows.append({**item, "consumption_liters_year": consumption, "cost_usd_year": line_cost, "cost_complete": complete})
    fuel_known_cost = sum(row["cost_usd_year"] for row in fuel_rows if row["cost_usd_year"] is not None)
    fuel_cost = fuel_known_cost if fuel_complete else None

    collected_t = operation["collected_t"]
    collection = model["collection"]
    collection_method = collection["method"]
    collection_cost = None
    collection_complete = bool(collection_method)
    worker_days = crew_days = effective_hours = productivity_t_per_worker_day = None
    manual_labor_cost = tools_cost = supervision_cost = mechanized_service_cost = None
    capacity_sufficient = None
    if collection_method == "per_tonne":
        collection_complete = collection["cost_usd_per_tonne"] is not None
        if collection_complete:
            collection_cost = collected_t * collection["cost_usd_per_tonne"]
    elif collection_method == "per_day":
        collection_complete = collection["cost_usd_per_day"] is not None
        if collection_complete:
            collection_cost = operation["collection_days"] * collection["cost_usd_per_day"]
    elif collection_method == "crew":
        if any(
            role["quantity"] not in (None, 0)
            and (role["id"] == "harvesting" or "recolec" in role["role"].casefold())
            for role in model["personnel"]
        ):
            raise ValueError("Recolección: el costo de cuadrilla ya incluye su personal; quitá el rol de recolección duplicado de la nómina.")
        manual_t = collected_t * collection["manual_share_pct"] / 100 if collection["manual_share_pct"] is not None else 0
        mechanized_t = collected_t * collection["mechanized_share_pct"] / 100 if collection["mechanized_share_pct"] is not None else 0
        productivity_t_per_worker_day = collection["productivity_t_per_worker_day"]
        if collection["productivity_kg_per_worker_hour"] is not None:
            effective_hours = collection["hours_per_worker_day"] * (1 - collection["unproductive_time_pct"] / 100)
            productivity_t_per_worker_day = collection["productivity_kg_per_worker_hour"] * effective_hours / 1000
        manual_complete = manual_t == 0 or all(collection[key] is not None for key in (
            "crew_count", "daily_cost_usd_per_worker", "tools_cost_usd_per_worker_day", "supervision_pct",
        )) and productivity_t_per_worker_day is not None
        mechanized_complete = mechanized_t == 0 or collection["mechanized_cost_usd_per_tonne"] is not None
        collection_complete = manual_complete and mechanized_complete
        if collection_complete:
            if manual_t > 0 and (collection["crew_count"] == 0 or productivity_t_per_worker_day == 0):
                capacity_sufficient = False
                collection_complete = False
            else:
                worker_days = manual_t / productivity_t_per_worker_day if manual_t else 0.0
                crew_days = worker_days / collection["crew_count"] if collection["crew_count"] else 0.0
                capacity_sufficient = crew_days <= operation["collection_days"]
                manual_labor_cost = worker_days * (collection["daily_cost_usd_per_worker"] or 0)
                tools_cost = worker_days * (collection["tools_cost_usd_per_worker_day"] or 0)
                supervision_cost = manual_labor_cost * (collection["supervision_pct"] or 0) / 100
                mechanized_service_cost = mechanized_t * (collection["mechanized_cost_usd_per_tonne"] or 0)
                collection_cost = manual_labor_cost + tools_cost + supervision_cost + mechanized_service_cost
    else:
        collection_complete = False
    collection_missing = []
    if collection_method == "per_tonne" and collection["cost_usd_per_tonne"] is None:
        collection_missing.append("tarifa USD/t recolectada")
    elif collection_method == "per_day" and collection["cost_usd_per_day"] is None:
        collection_missing.append("tarifa USD/jornada")
    elif collection_method == "crew":
        if manual_t > 0:
            if collection["crew_count"] is None or collection["crew_count"] == 0:
                collection_missing.append("cantidad de recolectores")
            if productivity_t_per_worker_day is None:
                collection_missing.append("productividad manual por jornada o por hora")
            for key, label in (
                ("daily_cost_usd_per_worker", "costo USD/persona/jornada"),
                ("tools_cost_usd_per_worker_day", "herramientas USD/persona/jornada"),
                ("supervision_pct", "porcentaje de supervisión"),
            ):
                if collection[key] is None:
                    collection_missing.append(label)
        if mechanized_t > 0 and collection["mechanized_cost_usd_per_tonne"] is None:
            collection_missing.append("servicio mecanizado USD/t")
    elif not collection_method:
        collection_missing.append("método de costo")

    transport = model["transport"]
    transport_method = transport["method"]
    transport_trips = transport_cost = None
    transport_complete = bool(transport_method)
    if transport_method == "none":
        transport_trips, transport_cost = 0, 0.0
    elif transport_method == "per_tonne_km":
        transport_complete = all(transport[key] is not None for key in ("distance_km", "rate_usd_per_tonne_km", "return_trip"))
        if transport_complete:
            distance_multiplier = 2 if transport["return_trip"] else 1
            transport_cost = collected_t * transport["distance_km"] * distance_multiplier * transport["rate_usd_per_tonne_km"]
    elif transport_method == "per_vehicle_km":
        transport_complete = all(transport[key] is not None for key in ("distance_km", "vehicle_capacity_t", "rate_usd_per_vehicle_km", "return_trip"))
        if transport_complete and collected_t > 0 and transport["vehicle_capacity_t"] == 0:
            transport_complete = False
        if transport_complete:
            transport_trips = math.ceil(collected_t / transport["vehicle_capacity_t"]) if collected_t else 0
            distance_multiplier = 2 if transport["return_trip"] else 1
            transport_cost = transport_trips * transport["distance_km"] * distance_multiplier * transport["rate_usd_per_vehicle_km"]

    industrial = model["industrial"]
    processed_t = operation["processed_t"]
    sold_kg = operation["sold_kg"]
    industrial_inputs = (
        industrial["maintenance_usd_per_year"],
        industrial["inputs_usd_per_processed_tonne"],
        industrial["packaging_usd_per_sold_kg"],
        industrial["other_opex_usd_per_year"],
    )
    industrial_complete = all(value is not None for value in industrial_inputs) and processed_t is not None and sold_kg is not None
    industrial_known_components = []
    if industrial["maintenance_usd_per_year"] is not None:
        industrial_known_components.append(industrial["maintenance_usd_per_year"])
    if industrial["inputs_usd_per_processed_tonne"] is not None and processed_t is not None:
        industrial_known_components.append(industrial["inputs_usd_per_processed_tonne"] * processed_t)
    if industrial["packaging_usd_per_sold_kg"] is not None and sold_kg is not None:
        industrial_known_components.append(industrial["packaging_usd_per_sold_kg"] * sold_kg)
    if industrial["other_opex_usd_per_year"] is not None:
        industrial_known_components.append(industrial["other_opex_usd_per_year"])
    industrial_known_cost = sum(industrial_known_components) if industrial_known_components else None
    industrial_cost = industrial_known_cost if industrial_complete else None

    opex_components = {
        "personnel": personnel_total if personnel_complete else None,
        "energy": energy_cost,
        "fuel": fuel_cost,
        "collection": collection_cost if collection_complete else None,
        "transport": transport_cost if transport_complete else None,
        "industrial": industrial_cost,
    }
    complete = all(value is not None for value in opex_components.values())
    known_components = {
        "personnel": personnel_total if personnel_total > 0 else (0.0 if personnel_complete else None),
        "energy": energy_known_cost,
        "fuel": fuel_known_cost,
        "collection": collection_cost,
        "transport": transport_cost,
        "industrial": industrial_known_cost,
    }
    subtotal = sum(value for value in known_components.values() if value is not None)
    return {
        "personnel": personnel_rows,
        "personnel_opex_usd_year": opex_components["personnel"],
        "personnel_known_subtotal_usd_year": personnel_total,
        "energy": {
            "tariff_usd_per_kwh": energy["tariff_usd_per_kwh"],
            "consumption_kwh_year": energy_kwh if energy_complete else None,
            "opex_usd_year": energy_cost,
            "known_opex_subtotal_usd_year": energy_known_cost,
            "equipment": energy_rows,
            "complete": energy_complete,
        },
        "fuel": {
            "consumption_liters_year": fuel_liters if fuel_complete else None,
            "opex_usd_year": fuel_cost,
            "known_opex_subtotal_usd_year": fuel_known_cost,
            "equipment": fuel_rows,
            "complete": fuel_complete,
        },
        "collection": {
            "method": collection_method,
            "collected_t": collected_t,
            "manual_share_pct": collection["manual_share_pct"],
            "mechanized_share_pct": collection["mechanized_share_pct"],
            "distance_to_collection_km": collection["distance_to_collection_km"],
            "worker_days": worker_days,
            "crew_days_required": crew_days,
            "hours_per_worker_day": collection["hours_per_worker_day"],
            "unproductive_time_pct": collection["unproductive_time_pct"],
            "effective_hours_per_worker_day": effective_hours,
            "productivity_kg_per_worker_hour": collection["productivity_kg_per_worker_hour"],
            "productivity_t_per_worker_day": productivity_t_per_worker_day,
            "manual_labor_cost_usd": manual_labor_cost,
            "tools_cost_usd": tools_cost,
            "supervision_cost_usd": supervision_cost,
            "mechanized_service_cost_usd": mechanized_service_cost,
            "capacity_sufficient": capacity_sufficient,
            "missing_inputs": collection_missing,
            "opex_usd_year": opex_components["collection"],
            "complete": collection_complete,
        },
        "transport": {
            "method": transport_method,
            "distance_km": transport["distance_km"],
            "trips": transport_trips,
            "opex_usd_year": opex_components["transport"],
            "complete": transport_complete,
        },
        "industrial_opex_usd_year": opex_components["industrial"],
        "opex_components_usd_year": opex_components,
        "known_opex_subtotal_usd_year": subtotal,
        "known_opex_components_usd_year": known_components,
        "opex_usd_year": subtotal if complete else None,
        "opex_complete": complete,
    }


def calculate_parametric_budget(
    value: Any,
    operation: dict[str, Any],
    *,
    participation_unit_usd: float = 5.0,
    shared_capex_usd: float = 0.0,
    shared_capex_complete: bool = True,
    shared_opex_usd_year: float = 0.0,
    shared_opex_complete: bool = True,
) -> dict[str, Any]:
    """Calculate costs and project returns; unknown inputs remain incomplete, never implicit zero."""
    model = validate_cost_model(value)
    costs = _annual_costs(model, operation)
    shared_capex = _number(shared_capex_usd, "CAPEX compartido", nullable=False)
    shared_opex = _number(shared_opex_usd_year, "OPEX compartido", nullable=False)
    investments = []
    known_investment_total = 0.0
    investments_complete = model["investment_reviewed"]
    for item in model["investments"]:
        complete = item["quantity"] is not None
        amount = None
        if item["quantity"] and item["quantity"] > 0:
            complete = complete and item["unit_cost_usd"] is not None
            if complete:
                amount = item["quantity"] * item["unit_cost_usd"]
        elif item["quantity"] == 0:
            amount = 0.0
        if not complete:
            investments_complete = False
        elif amount is not None:
            known_investment_total += amount
        investments.append({**item, "total_usd": amount, "cost_complete": complete})

    capex_known = shared_capex + known_investment_total
    capex_complete = investments_complete and shared_capex_complete
    capex = capex_known if capex_complete else None
    opex_components = dict(costs["opex_components_usd_year"])
    opex_components["existing_selected_assets"] = shared_opex if shared_opex_complete else None
    opex_complete = costs["opex_complete"] and shared_opex_complete
    known_opex = costs["known_opex_subtotal_usd_year"] + shared_opex
    opex = known_opex if opex_complete else None

    industrial = model["industrial"]
    working_capital_months = industrial["working_capital_months"]
    working_capital_complete = opex_complete and working_capital_months is not None
    working_capital = opex * working_capital_months / 12 if working_capital_complete else None
    revenue = operation.get("revenue_usd_year")
    revenue_complete = operation.get("revenue_complete", False) and revenue is not None
    ebitda = revenue - opex if revenue_complete and opex_complete else None
    investment_complete = capex_complete and working_capital_complete
    total_investment = capex + working_capital if investment_complete else None

    financial = model["financial"]
    finance_complete = (
        investment_complete and ebitda is not None
        and financial["discount_rate_pct"] is not None and financial["evaluation_years"] is not None
    )
    funding_complete = opex_complete and capex_complete and working_capital_complete
    cash_flow_table: list[dict[str, Any]] = []
    npv = irr = payback = None
    funding_target = capex + opex + working_capital if funding_complete else None
    funding_units = (
        math.ceil(funding_target / participation_unit_usd)
        if funding_target is not None and funding_target > 0 else (0 if funding_target == 0 else None)
    )
    if finance_complete:
        initial = -(total_investment or 0.0)
        cash_flow_table.append({
            "year": 0, "initial_investment_usd": total_investment,
            "working_capital_recovery_usd": 0.0, "net_cash_flow_usd": initial,
            "discount_factor": 1.0, "present_value_usd": initial,
        })
        rate = financial["discount_rate_pct"] / 100
        for year in range(1, financial["evaluation_years"] + 1):
            recovery = working_capital or 0.0 if year == financial["evaluation_years"] else 0.0
            flow = ebitda + recovery
            factor = 1 / (1 + rate) ** year
            cash_flow_table.append({
                "year": year, "initial_investment_usd": 0.0,
                "working_capital_recovery_usd": recovery, "net_cash_flow_usd": flow,
                "discount_factor": factor, "present_value_usd": flow * factor,
            })
        cash_flows = [row["net_cash_flow_usd"] for row in cash_flow_table]
        npv = sum(row["present_value_usd"] for row in cash_flow_table)
        irr = _irr(cash_flows)
        payback = 0.0 if total_investment == 0 else (total_investment / ebitda if ebitda > 0 else None)

    missing = []
    for key, complete_flag in (
        ("Personal", all(item["cost_complete"] for item in costs["personnel"])),
        ("Energía", costs["energy"]["complete"]), ("Combustible", costs["fuel"]["complete"]),
        ("Recolección", costs["collection"]["complete"]), ("Transporte", costs["transport"]["complete"]),
        ("Costos industriales", costs["industrial_opex_usd_year"] is not None),
        ("Maquinaria, infraestructura y servicios seleccionados", shared_capex_complete and shared_opex_complete),
        ("Inversiones adicionales", investments_complete), ("Capital de trabajo", working_capital_complete),
        ("Ingresos comerciales", revenue_complete), ("Tasa de descuento y horizonte", financial["discount_rate_pct"] is not None and financial["evaluation_years"] is not None),
    ):
        if not complete_flag:
            missing.append(key)

    return {
        **costs,
        "opex_components_usd_year": opex_components,
        "known_opex_subtotal_usd_year": known_opex,
        "opex_usd_year": opex,
        "opex_complete": opex_complete,
        "capex_components": {
            "existing_selected_assets_usd": shared_capex,
            "additional_investments_known_usd": known_investment_total,
            "additional_investments": investments,
        },
        "capex_known_subtotal_usd": capex_known,
        "capex_usd": capex,
        "capex_complete": capex_complete,
        "working_capital_months": working_capital_months,
        "working_capital_usd": working_capital,
        "working_capital_complete": working_capital_complete,
        "revenue_usd_year": revenue if revenue_complete else None,
        "ebitda_usd_year": ebitda,
        "total_initial_investment_usd": total_investment,
        "cash_flow_table": cash_flow_table,
        "discount_rate_pct": financial["discount_rate_pct"],
        "evaluation_years": financial["evaluation_years"],
        "npv_usd": npv,
        "irr_pct": irr,
        "payback_years": payback,
        "funding_target_usd": funding_target,
        "participation_unit_usd": participation_unit_usd,
        "funding_units_needed": funding_units,
        "missing_inputs": missing,
        "completeness": "completo con los datos ingresados" if not missing else "incompleto",
        "traceability": {
            "personnel": model["personnel"], "energy": model["energy"], "fuel": model["fuel"],
            "collection": model["collection"], "transport": model["transport"],
            "industrial": model["industrial"], "investments": investments,
            "financial": financial,
        },
        "methodology": [
            "Personal = cantidad × sueldo mensual × meses × (1 + cargas sociales/100); horas semanales se registran para trazabilidad, no prorratean el sueldo ingresado.",
            "Energía = kWh/año × tarifa USD/kWh; kWh/año proviene de kW × factor de carga × horas × días × cantidad o kWh/t × toneladas de la base elegida.",
            "Combustible = cantidad × L/h × horas/año × USD/L.",
            "Recolección usa un único método por escenario. La cuadrilla puede usar rendimiento t/persona/jornada o kg/persona/hora × horas programadas × (1 − improductivo); el costo manual agrega jornales, herramientas/persona/día y supervisión porcentual. El servicio mecanizado se calcula por tonelada y sus insumos/operadores/mantenimiento se cargan aparte.",
            "Transporte usa una única tarifa por t·km o vehículo·km; viajes = techo(toneladas/capacidad) y la distancia de retorno se incluye solo si se marca.",
            "OPEX industrial = mantenimiento no incluido en fichas de activos + insumos por tonelada procesada + envases por kg vendido + otros costos anuales.",
            "CAPEX adicional = cantidad × costo unitario. El terreno no tiene partida predeterminada; registrarlo solo ante una operación de adquisición real.",
            "Capital de trabajo = OPEX anual × meses de cobertura / 12; el flujo final recupera ese capital nominalmente.",
            "VAN/TIR son pre-impuestos, con EBITDA anual plano, sin inflación, deuda, depreciación, reinversiones ni valor residual; validar supuestos antes de usarlos como evaluación financiera.",
            "No se suman los importes del presupuesto manual legado ni el simulador simple; se mantienen separados para evitar conversiones y doble contabilización.",
        ],
    }