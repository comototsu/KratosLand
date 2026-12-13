"""Shared, traceable economic records and explicit unit normalization."""

from __future__ import annotations

import copy
import math
import re
from datetime import date
from typing import Any


ECONOMIC_CONTRACT_VERSION = 1
VALIDATION_STATUSES = {"validated", "estimated", "pending", "observed"}
PERIODS = {
    "unspecified", "transaction", "one_time", "hour", "day", "campaign", "month", "year", "lifetime",
}
RECORD_FIELDS = {
    "id", "category", "name", "value", "unit", "currency", "period", "scope", "source",
    "reference_date", "status", "includes", "excludes", "notes", "fx_to_project", "fx_date",
    "fx_source", "quality", "presentation", "market", "destination", "counterparty", "country",
    "minimum_volume_kg", "terms", "source_url", "certification_url", "commercial_status",
    "binding", "allowed_units", "calculation_value", "calculation_unit", "conversion",
}

_UNIT_ALIASES = {
    "tonne": "t", "tonnes": "t", "tons": "t", "hectare": "ha", "hectares": "ha",
    "hour": "h", "hours": "h", "litre": "L", "liter": "L", "liters": "L",
    "kilowatt-hour": "kWh", "kwh": "kWh", "kilometer": "km", "kilometre": "km",
    "t*km": "t·km", "t-km": "t·km", "t·km": "t·km", "usd/year": "USD/year",
    "usd/año": "USD/year", "usd/yr": "USD/year", "usd/month": "USD/month", "usd/jornada": "USD/day",
    "usd/mes": "USD/month", "usd/persona/día": "USD/person-day", "usd/person-day": "USD/person-day",
    "usd/kg": "USD/kg", "usd/t": "USD/t", "usd/l": "USD/L", "usd/kwh": "USD/kWh",
}

_BASE_UNITS: dict[str, tuple[str, float, str | None]] = {
    "kg": ("mass", 1.0, None),
    "t": ("mass", 1000.0, None),
    "ha": ("area", 1.0, None),
    "h": ("time", 1.0, None),
    "jornada": ("time_day", 1.0, None),
    "L": ("volume", 1.0, None),
    "kWh": ("energy", 1.0, None),
    "km": ("distance", 1.0, None),
    "t·km": ("freight", 1.0, None),
    "kW": ("power", 1.0, None),
    "L/h": ("flow_fuel", 1.0, None),
    "kg/h": ("flow_mass", 1.0, None),
    "t/h": ("flow_mass", 1000.0, None),
    "kWh/t": ("specific_energy", 0.001, None),
    "kWh/kg": ("specific_energy", 1.0, None),
    "t/person-day": ("productivity_person_day", 1.0, None),
    "kg/person-day": ("productivity_person_day", 0.001, None),
    "kg/person-hour": ("productivity_person_hour", 1.0, None),
    "%": ("ratio", 1.0, None),
    "year": ("duration_year", 1.0, None),
    "month": ("duration_month", 1.0, None),
    "USD": ("money", 1.0, "USD"),
    "USD/kg": ("price_mass", 1.0, "USD"),
    "USD/t": ("price_mass", 0.001, "USD"),
    "USD/L": ("price_volume", 1.0, "USD"),
    "USD/kWh": ("price_energy", 1.0, "USD"),
    "USD/person-day": ("price_person_day", 1.0, "USD"),
    "USD/person-month": ("price_person_month", 1.0, "USD"),
    "USD/year": ("money_rate", 1.0, "USD"),
    "USD/month": ("money_rate", 12.0, "USD"),
    "USD/day": ("money_rate_day", 1.0, "USD"),
    "USD/t·km": ("price_freight", 1.0, "USD"),
    "USD/vehicle-km": ("price_vehicle_distance", 1.0, "USD"),
    "USD/unit": ("price_unit", 1.0, "USD"),
}


def canonical_unit(unit: Any) -> str:
    if not isinstance(unit, str):
        raise ValueError("La unidad debe ser texto.")
    cleaned = unit.strip()
    return _UNIT_ALIASES.get(cleaned.casefold(), cleaned)


def unit_definition(unit: Any) -> tuple[str, float, str | None]:
    normalized = canonical_unit(unit)
    if normalized in _BASE_UNITS:
        return _BASE_UNITS[normalized]
    match = re.fullmatch(r"([A-Z]{3,5})/(kg|t|L|kWh|person-day|person-month|year|month|day|t·km|vehicle-km|unit)", normalized)
    if match:
        currency, denominator = match.groups()
        standard = f"USD/{denominator}"
        definition = _BASE_UNITS.get(standard)
        if definition:
            return definition[0], definition[1], currency
    if re.fullmatch(r"[A-Z]{3,5}", normalized):
        return "money", 1.0, normalized
    raise ValueError(f"Unidad no reconocida: {unit!r}.")


def allowed_units_for(unit: str, currency: str | None = None) -> list[str]:
    dimension, _, unit_currency = unit_definition(unit)
    currency = currency or unit_currency
    units = []
    for candidate in (*_BASE_UNITS, f"{currency}/kg", f"{currency}/t", f"{currency}/L", f"{currency}/kWh",
                      f"{currency}/person-day", f"{currency}/person-month", f"{currency}/year", f"{currency}/month",
                      f"{currency}/day", f"{currency}/t·km", f"{currency}/vehicle-km", f"{currency}/unit", currency):
        try:
            candidate_dimension, _, _ = unit_definition(candidate)
        except ValueError:
            continue
        if candidate_dimension == dimension:
            units.append(candidate)
    return list(dict.fromkeys(units))


def _fx_details(source_currency: str | None, target_currency: str | None, fx: Any) -> tuple[float, dict[str, Any] | None]:
    if source_currency == target_currency:
        return 1.0, None
    if not source_currency or not target_currency:
        raise ValueError("No se puede convertir moneda sin identificar ambas monedas.")
    if not isinstance(fx, dict):
        raise ValueError("La conversión de moneda requiere tipo de cambio, fecha y fuente explícitos.")
    rate = fx.get("rate")
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(rate) or rate <= 0:
        raise ValueError("El tipo de cambio debe ser finito y mayor que cero.")
    fx_source = fx.get("source")
    fx_date = fx.get("date")
    if not isinstance(fx_source, str) or not fx_source.strip() or not isinstance(fx_date, str):
        raise ValueError("La conversión de moneda requiere fecha y fuente.")
    try:
        date.fromisoformat(fx_date)
    except ValueError as error:
        raise ValueError("La fecha del tipo de cambio debe usar AAAA-MM-DD.") from error
    if fx.get("from_currency") not in (None, source_currency) or fx.get("to_currency") not in (None, target_currency):
        raise ValueError("Las monedas del tipo de cambio no coinciden con la conversión solicitada.")
    return float(rate), {
        "from_currency": source_currency, "to_currency": target_currency, "rate": float(rate),
        "date": fx_date, "source": fx_source.strip(),
    }


def convert_quantity(
    value: int | float,
    from_unit: str,
    to_unit: str,
    *,
    context: dict[str, Any] | None = None,
    fx: dict[str, Any] | None = None,
) -> float:
    """Convert compatible units; time-per-shift and FX require explicit context."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("El valor a convertir debe ser un número finito.")
    source_unit = canonical_unit(from_unit)
    target_unit = canonical_unit(to_unit)
    source_dimension, source_factor, source_currency = unit_definition(source_unit)
    target_dimension, target_factor, target_currency = unit_definition(target_unit)
    time_day_conversion = {source_dimension, target_dimension} == {"time", "time_day"}
    if source_dimension != target_dimension and not time_day_conversion:
        raise ValueError(f"Conversión dimensional incompatible: {source_unit} → {target_unit}.")
    if time_day_conversion:
        hours_per_day = (context or {}).get("hours_per_day")
        if isinstance(hours_per_day, bool) or not isinstance(hours_per_day, (int, float)) or not math.isfinite(hours_per_day) or hours_per_day <= 0:
            raise ValueError("Convertir horas y jornadas requiere horas_per_day explícito.")
        source_factor = float(hours_per_day) if source_unit == "jornada" else 1.0
        target_factor = float(hours_per_day) if target_unit == "jornada" else 1.0
    fx_rate, _ = _fx_details(source_currency, target_currency, fx)
    return float(value) * source_factor * fx_rate / target_factor


def conversion_trace(
    value: int | float,
    from_unit: str,
    to_unit: str,
    *,
    context: dict[str, Any] | None = None,
    fx: dict[str, Any] | None = None,
) -> dict[str, Any]:
    converted = convert_quantity(value, from_unit, to_unit, context=context, fx=fx)
    return {
        "input_value": value,
        "input_unit": canonical_unit(from_unit),
        "output_value": converted,
        "output_unit": canonical_unit(to_unit),
        "fx": copy.deepcopy(_fx_details(unit_definition(from_unit)[2], unit_definition(to_unit)[2], fx)[1]),
    }


def validate_economic_record(value: Any, project_currency: str | None = None) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("El parámetro económico debe ser un objeto.")
    missing = {"id", "category", "name", "value", "unit", "currency", "period", "scope", "source", "reference_date", "status", "includes", "excludes", "notes"} - set(value)
    if missing:
        raise ValueError(f"Faltan campos del contrato económico: {', '.join(sorted(missing))}.")
    record = copy.deepcopy(value)
    for key, limit in (("id", 180), ("category", 80), ("name", 180), ("unit", 80), ("currency", 5), ("period", 40), ("scope", 240), ("source", 500), ("notes", 1000)):
        text = record[key]
        if not isinstance(text, str) or len(text.strip()) > limit or (key in {"id", "category", "name", "unit", "currency", "period"} and not text.strip()):
            raise ValueError(f"El campo económico {key} es inválido.")
        record[key] = text.strip()
    record["unit"] = canonical_unit(record["unit"])
    if not isinstance(record["reference_date"], str):
        raise ValueError("La fecha de referencia debe ser texto en formato AAAA-MM-DD.")
    if not isinstance(record["status"], str):
        raise ValueError("El estado de validación debe ser texto.")
    if project_currency and record["currency"] != project_currency and record.get("fx_to_project") is None:
        raise ValueError(f"La moneda {record['currency']} difiere de {project_currency}; documentá tipo de cambio, fecha y fuente.")
    if project_currency and record["currency"] != project_currency:
        if not isinstance(record.get("fx_to_project"), (int, float)) or isinstance(record.get("fx_to_project"), bool) or record["fx_to_project"] <= 0:
            raise ValueError("El tipo de cambio hacia la moneda del proyecto debe ser mayor que cero.")
        if not isinstance(record.get("fx_date"), str) or not record["fx_date"] or not isinstance(record.get("fx_source"), str) or not record["fx_source"].strip():
            raise ValueError("El tipo de cambio requiere fecha y fuente.")
        try:
            date.fromisoformat(record["fx_date"])
        except ValueError as error:
            raise ValueError("La fecha del tipo de cambio debe usar AAAA-MM-DD.") from error
    if record["status"] not in VALIDATION_STATUSES:
        raise ValueError("El estado debe ser validated, estimated, pending u observed.")
    if record["period"] not in PERIODS:
        raise ValueError(f"Período no reconocido: {record['period']}.")
    expected_period = {
        "USD/year": "year", "USD/month": "month", "USD/day": "day",
        "USD/person-day": "day", "USD/person-month": "month",
    }.get(record["unit"])
    if expected_period and record["period"] != expected_period:
        raise ValueError(f"La unidad {record['unit']} requiere período {expected_period}, no {record['period']}.")
    dimension, _, unit_currency = unit_definition(record["unit"])
    if unit_currency and unit_currency != record["currency"]:
        raise ValueError("La moneda del registro no coincide con la moneda expresada en su unidad.")
    amount = record["value"]
    if amount is not None and (isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount < 0):
        raise ValueError("El valor económico debe ser nulo o un número finito no negativo.")
    for key in ("includes", "excludes"):
        items = record[key]
        if not isinstance(items, list) or len(items) > 100 or any(not isinstance(item, str) or len(item) > 160 for item in items):
            raise ValueError(f"{key} debe ser una lista de hasta 100 conceptos de texto.")
        record[key] = list(dict.fromkeys(item.strip() for item in items if item.strip()))
    if record["reference_date"]:
        try:
            date.fromisoformat(record["reference_date"])
        except ValueError as error:
            raise ValueError("La fecha de referencia debe usar AAAA-MM-DD.") from error
    if amount is not None:
        record.setdefault("calculation_value", amount)
        record.setdefault("calculation_unit", record["unit"])
    return record


def _base_record(
    record_id: str,
    category: str,
    name: str,
    value: Any,
    unit: str,
    currency: str,
    period: str,
    scope: str,
    *,
    source: str = "",
    reference_date: str = "",
    status: str = "pending",
    notes: str = "",
    binding: dict[str, Any] | None = None,
    allowed_units: list[str] | None = None,
    includes: list[str] | None = None,
    excludes: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "id": record_id, "category": category, "name": name, "value": value, "unit": unit,
        "currency": currency, "period": period, "scope": scope, "source": source,
        "reference_date": reference_date, "status": status, "includes": includes or [],
        "excludes": excludes or [], "notes": notes, "binding": binding or {},
        "allowed_units": allowed_units or [unit],
    }


_SIMPLE_COST_FIELDS = (
    ("personnel_cost_ars_year", "Personal de planta y administración", "Personal", "general annual OPEX"),
    ("energy_cost_ars_year", "Energía", "Energía", "general annual OPEX"),
    ("fuel_cost_ars_year", "Combustible", "Combustible", "general annual OPEX"),
    ("maintenance_cost_ars_year", "Mantenimiento", "Mantenimiento", "general annual OPEX"),
    ("transport_cost_ars_year", "Transporte y logística", "Transporte", "general annual OPEX"),
    ("inputs_cost_ars_year", "Insumos", "Insumos", "general annual OPEX"),
    ("other_cost_ars_year", "Administración y otros", "Administración", "general annual OPEX"),
)


def records_from_simple_scenario(
    scenario: dict[str, Any],
    project: dict[str, Any],
    commercial_profile: dict[str, Any],
    metadata: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    parameters = scenario["parameters"]
    currency = project["currency"]
    scope = f"Simulador simple · {scenario['name']}"
    records = []
    for key, label, category, included in _SIMPLE_COST_FIELDS:
        records.append(_base_record(
            f"simple:{scenario['id']}:parameter:{key}", "opex", label, parameters.get(key), f"{currency}/year", currency,
            "year", scope, notes="Importe legado anual; el motor lo suma sin escalarlo por recursos físicos.",
            binding={"kind": "simple_parameter", "scenario_id": scenario["id"], "parameter_key": key},
            includes=[included],
        ))
    for key, label, category, unit, period in (
        ("capex_ars", "Inversión inicial (CAPEX)", "capex", currency, "one_time"),
        ("working_capital_ars", "Capital de trabajo inicial", "working_capital", currency, "one_time"),
        ("commercial_cost_pct", "Costos de comercialización", "commercial_cost", "%", "year"),
        ("discount_rate_pct", "Tasa de descuento", "finance", "%", "year"),
        ("evaluation_years", "Horizonte de evaluación", "finance", "year", "lifetime"),
    ):
        records.append(_base_record(
            f"simple:{scenario['id']}:parameter:{key}", category, label, parameters.get(key), unit, currency, period, scope,
            notes="Parámetro de entrada histórico; sin metadatos de fuente/unidad original." if key in {"harvest_cost_ars_per_kg", "capex_ars", "working_capital_ars"} else "Parámetro usado por el motor financiero.",
            binding={"kind": "simple_parameter", "scenario_id": scenario["id"], "parameter_key": key},
        ))
    collection_unit = parameters.get("collection_cost_unit")
    collection_unit_is_legacy = collection_unit is None
    collection_unit = collection_unit or "kg"
    collection_contract_unit = "day" if collection_unit == "jornada" else collection_unit
    collection_period = "day" if collection_unit == "jornada" else "transaction"
    collection_record = _base_record(
        f"simple:{scenario['id']}:parameter:harvest_cost_ars_per_kg", "harvesting", "Tarifa de recolección",
        parameters.get("harvest_cost_ars_per_kg"), f"{currency}/{collection_contract_unit}", currency,
        collection_period, scope,
        notes=(
            "La unidad original no está registrada; la ejecución histórica la aplicaba como costo por kg. "
            "Confirmar importe, unidad, alcance y fuente."
            if collection_unit_is_legacy
            else "Unidad explícita configurada; requiere fuente y alcance verificables."
        ),
        binding={"kind": "simple_parameter", "scenario_id": scenario["id"], "parameter_key": "harvest_cost_ars_per_kg"},
        allowed_units=[f"{currency}/kg", f"{currency}/t", f"{currency}/day"],
    )
    if collection_unit in {"kg", "t"} and isinstance(collection_record["value"], (int, float)):
        collection_record["calculation_value"] = convert_quantity(
            collection_record["value"], f"{currency}/{collection_unit}", f"{currency}/kg"
        )
        collection_record["calculation_unit"] = f"{currency}/kg"
        collection_record["conversion"] = {
            "input_value": collection_record["value"],
            "input_unit": f"{currency}/{collection_unit}",
            "normalized_value": collection_record["calculation_value"],
            "normalized_unit": f"{currency}/kg",
        }
    records.append(collection_record)
    for line in commercial_profile.get("lines", []):
        product = line.get("product_key", "product")
        unit = f"{line.get('currency', currency)}/{line.get('price_unit', 'kg')}"
        source_status = {"estimate": "estimated", "requested": "pending", "quoted": "estimated", "verified": "validated"}.get(line.get("status"), "observed")
        record = _base_record(
            f"simple:{scenario['id']}:commercial:{line['id']}", "commercial_price", f"{product} · {line.get('quality', 'unspecified')}",
            line.get("price_value"), unit, line.get("currency", currency), "transaction", scope,
            source=line.get("source", ""), reference_date=line.get("quote_date", ""), status=source_status,
            notes="La línea del perfil comercial es la fuente usada para ingresos; los campos heredados *_price pueden divergir.",
            binding={"kind": "commercial_line", "scenario_id": scenario["id"], "line_id": line["id"], "product_key": product, "ephemeral_profile": scenario.get("commercial_profile") is None},
            allowed_units=[f"{line.get('currency', currency)}/kg", f"{line.get('currency', currency)}/t"],
            excludes=["producto no asignado a esta línea"],
        )
        record.update({
            "fx_to_project": line.get("fx_to_project"), "fx_date": line.get("fx_date", ""),
            "fx_source": line.get("fx_source", ""), "quality": line.get("quality", ""),
            "presentation": line.get("presentation", ""), "market": line.get("market", ""),
            "destination": line.get("country", ""), "counterparty": line.get("counterparty", ""),
            "country": line.get("country", ""), "minimum_volume_kg": line.get("minimum_volume_kg", 0),
            "terms": line.get("terms", ""), "source_url": line.get("source_url", ""),
            "certification_url": line.get("certification_url", ""), "commercial_status": line.get("status", ""),
            "calculation_value": line["price_per_kg_normalized"] * line.get("fx_to_project", 1),
            "calculation_unit": f"{currency}/kg",
            "conversion": {
                "from_value": line["price_value"], "from_unit": unit,
                "normalized_quote_value": line["price_per_kg_normalized"],
                "normalized_quote_unit": f"{line['currency']}/kg",
                "fx_to_project": line.get("fx_to_project", 1),
                "fx_date": line.get("fx_date", ""), "fx_source": line.get("fx_source", ""),
            },
        })
        records.append(record)
    for record in records:
        extra = (metadata or {}).get(record["id"], {})
        for key in ("scope", "source", "reference_date", "status", "includes", "excludes", "notes"):
            if key in extra:
                record[key] = copy.deepcopy(extra[key])
        validate_economic_record(record)
    return records


_PLAN_FIELDS: tuple[tuple[tuple[str, ...], str, str, str], ...] = (
    (("collection", "cost_usd_per_tonne"), "Tarifa de recolección", "USD/t", "transaction"),
    (("collection", "cost_usd_per_day"), "Servicio de recolección", "USD/day", "day"),
    (("collection", "daily_cost_usd_per_worker"), "Costo de recolector", "USD/person-day", "day"),
    (("collection", "hours_per_worker_day"), "Horas programadas de recolección", "h", "day"),
    (("collection", "unproductive_time_pct"), "Tiempo improductivo de recolección", "%", "day"),
    (("collection", "productivity_kg_per_worker_hour"), "Rendimiento horario manual", "kg/person-hour", "hour"),
    (("collection", "tools_cost_usd_per_worker_day"), "Herramientas por recolector", "USD/person-day", "day"),
    (("collection", "supervision_pct"), "Supervisión de recolección", "%", "day"),
    (("collection", "mechanized_cost_usd_per_tonne"), "Servicio de recolección mecanizada", "USD/t", "transaction"),
    (("transport", "rate_usd_per_tonne_km"), "Tarifa de transporte", "USD/t·km", "transaction"),
    (("transport", "rate_usd_per_vehicle_km"), "Tarifa por vehículo-km", "USD/vehicle-km", "transaction"),
    (("industrial", "maintenance_usd_per_year"), "Mantenimiento industrial", "USD/year", "year"),
    (("industrial", "inputs_usd_per_processed_tonne"), "Insumos por tonelada procesada", "USD/t", "transaction"),
    (("industrial", "packaging_usd_per_sold_kg"), "Empaque por kg vendido", "USD/kg", "transaction"),
    (("industrial", "other_opex_usd_per_year"), "Otros OPEX", "USD/year", "year"),
    (("financial", "discount_rate_pct"), "Tasa de descuento", "%", "year"),
    (("financial", "evaluation_years"), "Horizonte de evaluación", "year", "lifetime"),
)


def records_from_plan_scenario(
    plan_record: dict[str, Any],
    scenario: dict[str, Any],
    metadata: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    model = scenario.get("economic_inputs", {})
    scope = f"Plan AgroFi · {scenario['name']}"
    records = []

    def add(path: tuple[str, ...], name: str, unit: str, period: str, category: str = "opex") -> None:
        value: Any = model
        for part in path:
            value = value.get(part) if isinstance(value, dict) else None
        record_id = f"plan:{plan_record['project_id']}:{scenario['id']}:{'.'.join(path)}"
        parent: Any = model
        for part in path[:-1]:
            parent = parent.get(part, {}) if isinstance(parent, dict) else {}
        trace = parent if isinstance(parent, dict) else {}
        unit_currency = unit.split("/", 1)[0] if unit.startswith("USD") else "USD"
        row = _base_record(
            record_id, category, name, value, unit, unit_currency, period, scope,
            source=trace.get("source", ""), reference_date=trace.get("date", ""),
            status={"Pendiente": "pending", "Estimado": "estimated", "Cotizado": "estimated", "Validado": "validated"}.get(trace.get("status"), "pending"),
            notes="Parámetro del presupuesto paramétrico; el dato se conserva en su unidad de cálculo.",
            binding={"kind": "plan_input", "project_id": plan_record["project_id"], "scenario_id": scenario["id"], "path": list(path), "metadata_path": list(path[:-1])},
            allowed_units=[unit],
        )
        extra = (metadata or {}).get(record_id, {})
        for key in ("scope", "source", "reference_date", "status", "includes", "excludes", "notes"):
            if key in extra:
                row[key] = copy.deepcopy(extra[key])
        records.append(validate_economic_record(row))

    for path, label, unit, period in _PLAN_FIELDS:
        if path[0] in model and path[1] in model[path[0]]:
            category = "finance" if path[0] == "financial" else "opex"
            add(path, label, unit, period, category)
    for group, fields in (
        ("personnel", (("monthly_salary_usd", "USD/person-month", "Salario mensual"), ("social_charges_pct", "%", "Cargas sociales"))),
        ("energy", (("tariff_usd_per_kwh", "USD/kWh", "Tarifa eléctrica"),)),
        ("fuel", (("price_usd_per_liter", "USD/L", "Precio de combustible"),)),
    ):
        entries = model.get(group, []) if group == "personnel" else ([model.get(group, {})] if isinstance(model.get(group), dict) else [])
        for index, entry in enumerate(entries):
            for key, unit, label in fields:
                if key not in entry:
                    continue
                if group == "personnel":
                    path = (group, str(index), key)
                    value = entry[key]
                    record_id = f"plan:{plan_record['project_id']}:{scenario['id']}:{'.'.join(path)}"
                    currency = "USD"
                    records.append(validate_economic_record(_base_record(
                        record_id, "payroll" if key == "monthly_salary_usd" else "opex", f"{entry.get('role', 'Personal')} · {label}",
                        value, unit, currency, "month" if "month" in unit else "year", scope,
                        source=entry.get("source", ""), reference_date=entry.get("date", ""),
                        status={"Pendiente": "pending", "Estimado": "estimated", "Cotizado": "estimated", "Validado": "validated"}.get(entry.get("status"), "pending"),
                        notes="La cantidad y meses de trabajo son factores separados del cálculo de nómina.",
                        binding={"kind": "plan_input", "project_id": plan_record["project_id"], "scenario_id": scenario["id"], "path": list(path), "metadata_path": [group, str(index)], "entry_id": entry.get("id")},
                        allowed_units=[unit],
                    )))
                else:
                    add((group, key), label, unit, "transaction", "opex")
    for group, list_name, fields in (
        ("energy", "equipment", (("power_kw", "kW", "Potencia"), ("energy_kwh_per_t", "kWh/t", "Consumo específico"))),
        ("fuel", "equipment", (("liters_per_hour", "L/h", "Consumo de combustible"), ("price_usd_per_liter", "USD/L", "Precio de combustible"))),
        ("investments", "investments", (("unit_cost_usd", "USD/unit", "Inversión unitaria"),)),
    ):
        entries = model.get(group, {}).get(list_name, []) if group != "investments" else model.get(list_name, [])
        for index, entry in enumerate(entries):
            for key, unit, label in fields:
                if key not in entry:
                    continue
                path = (list_name, str(index), key) if group == "investments" else (group, list_name, str(index), key)
                value = entry.get(key)
                record_id = f"plan:{plan_record['project_id']}:{scenario['id']}:{'.'.join(path)}"
                records.append(validate_economic_record(_base_record(
                    record_id, "capex" if group == "investments" else "opex", f"{entry.get('name', 'Equipo')} · {label}",
                    value, unit, "USD", "one_time" if group == "investments" else "transaction", scope,
                    source=entry.get("source", ""), reference_date=entry.get("date", ""),
                    status={"Pendiente": "pending", "Estimado": "estimated", "Cotizado": "estimated", "Validado": "validated"}.get(entry.get("status"), "pending"),
                    notes="Unidad ligada al campo operativo existente.",
                    binding={"kind": "plan_input", "project_id": plan_record["project_id"], "scenario_id": scenario["id"], "path": list(path), "metadata_path": path[:-1], "entry_id": entry.get("id")},
                    allowed_units=[unit],
                )))
    return records


def audit_economic_records(records: list[dict[str, Any]], project_currency: str) -> dict[str, Any]:
    counts = {status: sum(record["status"] == status for record in records) for status in sorted(VALIDATION_STATUSES)}
    alerts: list[dict[str, Any]] = []
    for record in records:
        if record["status"] == "validated" and (not record["source"] or not record["reference_date"]):
            alerts.append({"severity": "critical", "code": "validated_without_evidence", "record_id": record["id"], "message": f"{record['name']}: figura validado sin fuente y fecha."})
        if record["value"] is None:
            alerts.append({"severity": "warning", "code": "missing_value", "record_id": record["id"], "message": f"{record['name']}: falta un valor; no se sustituye por cero."})
        if record["currency"] != project_currency and record.get("fx_to_project") is None:
            alerts.append({"severity": "warning", "code": "currency_mismatch", "record_id": record["id"], "message": f"{record['name']}: moneda {record['currency']} distinta de {project_currency} sin tipo de cambio explícito."})
    declared = {}
    for record in records:
        scope = record["scope"]
        for concept in record["includes"]:
            key = (scope, concept.casefold())
            if key in declared:
                alerts.append({"severity": "warning", "code": "possible_overlap", "record_id": record["id"], "message": f"Posible doble contabilización de «{concept}» entre {declared[key]} y {record['name']}; no se eliminó ninguna partida."})
            else:
                declared[key] = record["name"]
    return {
        "contract_version": ECONOMIC_CONTRACT_VERSION,
        "record_count": len(records),
        "status_counts": counts,
        "missing_source_count": sum(not record["source"] for record in records),
        "missing_reference_date_count": sum(not record["reference_date"] for record in records),
        "complete": all(record["value"] is not None and record["status"] != "pending" for record in records),
        "critical_alert_count": sum(alert["severity"] == "critical" for alert in alerts),
        "alert_count": len(alerts),
        "alerts": alerts,
        "assumptions": [record["id"] for record in records if record["status"] in {"estimated", "observed"}],
        "project_currency": project_currency,
    }