"""Small JSON repository for local projects, scenarios, and saved runs."""

from __future__ import annotations

import copy
import json
import math
import os
import shutil
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .commercial import default_commercial_profile, simulate_commercial, validate_commercial_profile
from .economic_contract import (
    ECONOMIC_CONTRACT_VERSION,
    audit_economic_records,
    convert_quantity,
    records_from_plan_scenario,
    records_from_simple_scenario,
    validate_economic_record,
)
from .engine import DEFAULT_PARAMETERS, default_scenarios, validate_parameters
from .planning import calculate_scenario, default_plan, validate_plan
from .pricing import HYPOTHESIS_USD_PER_TONNE, make_price_profile, make_unit_hypothesis_profile, run_price_analysis


def _id() -> str:
    return uuid.uuid4().hex


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _demo_economic_parameters(parameters: dict[str, Any]) -> dict[str, Any]:
    demo = copy.deepcopy(parameters)
    for key in (
        "personnel_cost_ars_year", "energy_cost_ars_year", "fuel_cost_ars_year",
        "maintenance_cost_ars_year", "transport_cost_ars_year", "inputs_cost_ars_year",
        "other_cost_ars_year", "capex_ars", "working_capital_ars",
    ):
        demo[key] = DEFAULT_PARAMETERS[key]
    demo["harvest_cost_ars_per_kg"] = 450
    demo["collection_cost_unit"] = "t"
    demo["manual_collection_pct"] = 100
    demo["mechanized_collection_pct"] = 0
    return validate_parameters(demo)


def default_data() -> dict[str, Any]:
    project_id = _id()
    project = {
        "id": project_id,
        "name": "Explotación de algarrobales naturales de Pipanaco",
        "description": "Recolección, procesamiento y comercialización de vainas de algarrobo. Proyecto demostrativo: los supuestos no son mediciones verificadas.",
        "location": "Catamarca, Argentina",
        "area_ha": 200,
        "exploitation_type": "Recolección de bosque nativo",
        "activity": "Recolección, procesamiento y comercialización de vainas de algarrobo",
        "currency": "USD",
        "campaign_reference": "",
        "created_at": _now(),
    }
    scenarios = []
    for template in default_scenarios(project["area_ha"]):
        scenario_id = _id()
        parameters = validate_parameters(template["parameters"])
        scenarios.append(
            {
                "id": scenario_id,
                "project_id": project_id,
                "name": template["name"],
                "parameters": parameters,
                "updated_at": _now(),
                "last_run": None,
            }
        )
    plan = {"project_id": project_id, "data": default_plan(project["area_ha"]), "updated_at": _now()}
    return {"version": 1, "projects": [project], "scenarios": scenarios, "runs": [], "plans": [plan], "tokenizations": []}


def _merge_missing_defaults(value: Any, defaults: Any, *, fallback_first: bool = False) -> Any:
    if isinstance(value, dict) and isinstance(defaults, dict):
        merged = copy.deepcopy(value)
        for key, default in defaults.items():
            if key not in merged:
                merged[key] = copy.deepcopy(default)
            else:
                merged[key] = _merge_missing_defaults(
                    merged[key],
                    default,
                    fallback_first=key in {"scenarios", "sectors", "machinery"},
                )
        return merged
    if isinstance(value, list) and isinstance(defaults, list):
        defaults_by_id = {
            item["id"]: item
            for item in defaults
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
        fallback = defaults[0] if fallback_first and defaults else None
        return [
            _merge_missing_defaults(
                item,
                defaults_by_id.get(item.get("id"), fallback),
            )
            if isinstance(item, dict) and (item.get("id") in defaults_by_id or fallback is not None)
            else copy.deepcopy(item)
            for item in value
        ]
    return copy.deepcopy(value)


def _migrate_plan_data(data: Any, total_surface_ha: float) -> Any:
    if not isinstance(data, dict):
        return copy.deepcopy(data)
    migrated = copy.deepcopy(data)
    scenarios = migrated.get("scenarios", [])
    if isinstance(scenarios, list):
        for scenario in scenarios:
            if not isinstance(scenario, dict):
                continue
            for legacy, current_fields in (
                ("flour_yield_pct", ("integral_flour_yield_pct", "pulp_flour_yield_pct")),
                ("flour_sales_pct", ("integral_flour_sales_pct", "pulp_flour_sales_pct")),
                ("flour_price_usd_kg", ("integral_flour_price_usd_kg", "pulp_flour_price_usd_kg")),
            ):
                if legacy in scenario:
                    if scenario[legacy] is not None:
                        for current in current_fields:
                            scenario.setdefault(current, scenario[legacy])
                    scenario.pop(legacy)
    facilities = migrated.get("facilities", [])
    if isinstance(facilities, list):
        for facility in facilities:
            if not isinstance(facility, dict) or "construction_alternatives" in facility:
                continue
            facility["construction_alternatives"] = [{
                "id": "base",
                "name": "Base",
                "method": "Pendiente de definir",
                "notes": "",
                "costs_usd": copy.deepcopy(facility.get("costs_usd", {})),
            }]
            facility["active_construction_alternative_id"] = "base"
    return _merge_missing_defaults(migrated, default_plan(total_surface_ha))


class AgroYieldStore:
    """Thread-safe local JSON persistence; runs entirely without blockchain access."""

    def __init__(self, path: str | Path | None = None):
        if path is None:
            path = os.environ.get("AGROYIELD_DATA_FILE")
        self.path = Path(path) if path else Path.home() / ".local" / "share" / "kratosland" / "agroyield.json"
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self._data = json.loads(self.path.read_text(encoding="utf-8"))
            self._validate_file(self._data)
            self._migrate_plans()
        else:
            self._data = default_data()
            self._write()

    @staticmethod
    def _validate_file(data: Any) -> None:
        if (
            not isinstance(data, dict)
            or data.get("version") != 1
            or not all(isinstance(data.get(key), list) for key in ("projects", "scenarios", "runs"))
        ):
            raise ValueError("El archivo de datos AgroYield no tiene un formato compatible; no se modificó.")

    def _write(self) -> None:
        payload = json.dumps(self._data, ensure_ascii=False, indent=2, allow_nan=False)
        handle, temporary_path = tempfile.mkstemp(prefix=".agroyield-", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                file.write(payload)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary_path, self.path)
        finally:
            if os.path.exists(temporary_path):
                os.unlink(temporary_path)

    def _commit(self) -> None:
        self._write()

    def _migrate_plans(self) -> None:
        """Add planning records and fields to existing local state files."""
        if "plans" not in self._data:
            self._data["plans"] = []
        changed = False
        for project in self._data["projects"]:
            record = next(
                (
                    item
                    for item in self._data["plans"]
                    if isinstance(item, dict) and item.get("project_id") == project.get("id")
                ),
                None,
            )
            if record is None:
                self._data["plans"].append(
                    {"project_id": project["id"], "data": default_plan(project.get("area_ha", 200)), "updated_at": _now()}
                )
                changed = True
                continue
            total_surface = project.get("area_ha", 200)
            migrated = _migrate_plan_data(record.get("data"), total_surface)
            if migrated != record.get("data"):
                record["data"] = migrated
                changed = True
        if changed:
            self._commit()

    def state(self) -> dict[str, Any]:
        with self._lock:
            state = copy.deepcopy(self._data)
            state.setdefault("price_migrations", [])
            state.setdefault("tokenizations", [])
            projects = {item["id"]: item for item in state["projects"]}
            for scenario in state["scenarios"]:
                project = projects[scenario["project_id"]]
                scenario["commercial_profile"] = self._scenario_commercial_profile(scenario, project)
            for record in state.get("plans", []):
                plan = record["data"]
                record["results"] = [calculate_scenario(plan, item["id"]) for item in plan["scenarios"]]
            state["economic_registry"] = [self._economic_registry(project["id"]) for project in self._data["projects"]]
            registries = {item["project_id"]: item for item in state["economic_registry"]}
            for scenario in state["scenarios"]:
                registry = registries[scenario["project_id"]]
                scenario["economic_quality"] = self._scenario_economic_quality(
                    registry, scenario["id"], "simple_parameter", "commercial_line"
                )
            for plan_record in state.get("plans", []):
                registry = registries[plan_record["project_id"]]
                for result in plan_record.get("results", []):
                    result["economic_quality"] = self._scenario_economic_quality(
                        registry, result["scenario"]["id"], "plan_input"
                    )
            return state

    @staticmethod
    def _scenario_commercial_profile(scenario: dict[str, Any], project: dict[str, Any]) -> dict[str, Any]:
        profile = scenario.get("commercial_profile")
        if profile is None:
            profile = default_commercial_profile(scenario["parameters"], project["currency"])
            for line in profile["lines"]:
                line["id"] = f"legacy-{scenario['id']}-{line['product_key']}"
        return validate_commercial_profile(profile, project["currency"])

    def _economic_registry(self, project_id: str) -> dict[str, Any]:
        project = self._project(project_id)
        metadata = self._data.get("economic_metadata", {}).get(project_id, {})
        records = []
        warnings = []
        project_scenarios = [item for item in self._data["scenarios"] if item["project_id"] == project_id]
        for scenario in project_scenarios:
            profile = self._scenario_commercial_profile(scenario, project)
            scenario_records = records_from_simple_scenario(scenario, project, profile, metadata)
            records.extend(scenario_records)
            for line in profile["lines"]:
                price_keys = {
                    "flour": ("flour_price", "flour_price_unit", "flour_price_per_kg"),
                    "seeds": ("seed_price", "seed_price_unit", "seed_price_per_kg"),
                    "byproducts": ("byproduct_price", "byproduct_price_unit", "byproduct_price_per_kg"),
                }
                price_key, unit_key, legacy_key = price_keys[line["product_key"]]
                parameters = scenario["parameters"]
                legacy_value = parameters.get(price_key, parameters.get(legacy_key))
                if legacy_value is None:
                    continue
                if unit_key not in parameters:
                    warnings.append({
                        "severity": "warning", "code": "ambiguous_legacy_price_unit",
                        "scenario_id": scenario["id"],
                        "record_id": f"simple:{scenario['id']}:commercial:{line['id']}",
                        "message": f"{scenario['name']} · {line['product_key']}: el campo heredado no conserva unidad explícita; no se infirió para la auditoría y el perfil sigue siendo la fuente del cálculo.",
                    })
                    continue
                legacy_unit = parameters.get(unit_key, "kg")
                try:
                    legacy_normalized = convert_quantity(
                        legacy_value, f"{project['currency']}/{legacy_unit}", f"{project['currency']}/kg"
                    )
                    profile_normalized = line["price_per_kg_normalized"]
                    if line["currency"] == project["currency"] and not math.isclose(
                        legacy_normalized, profile_normalized, rel_tol=1e-9, abs_tol=1e-9
                    ):
                        warnings.append({
                            "severity": "warning", "code": "commercial_source_divergence",
                            "scenario_id": scenario["id"],
                            "record_id": f"simple:{scenario['id']}:commercial:{line['id']}",
                            "message": f"{scenario['name']} · {line['product_key']}: el perfil usa {profile_normalized:g} {project['currency']}/kg; el campo heredado equivale a {legacy_normalized:g}. El perfil comercial es la fuente del cálculo.",
                        })
                except ValueError:
                    warnings.append({
                        "severity": "warning", "code": "legacy_price_unit_invalid",
                        "scenario_id": scenario["id"],
                        "record_id": f"simple:{scenario['id']}:commercial:{line['id']}",
                        "message": f"{scenario['name']} · {line['product_key']}: no se pudo comparar la unidad heredada con la línea comercial.",
                    })

        plan_record = next((item for item in self._data.get("plans", []) if item["project_id"] == project_id), None)
        if plan_record:
            for plan_scenario in plan_record["data"].get("scenarios", []):
                records.extend(records_from_plan_scenario(plan_record, plan_scenario, metadata))
                result = calculate_scenario(plan_record["data"], plan_scenario["id"])
                for product, storage in result["industrial"]["product_storage"].items():
                    if storage["shortfall_t"] is not None and storage["shortfall_t"] > 0:
                        warnings.append({
                            "severity": "critical", "code": "storage_insufficient",
                            "scenario_id": plan_scenario["id"],
                            "record_id": f"plan:{project_id}:{plan_scenario['id']}:storage:{product}",
                            "message": f"{plan_scenario['name']} · almacenamiento {product}: faltan {storage['shortfall_t']:.3f} t de capacidad.",
                        })

        audit = audit_economic_records(records, project["currency"])
        cost_defaults = DEFAULT_PARAMETERS
        for scenario in project_scenarios:
            if "collection_cost_unit" not in scenario["parameters"]:
                warnings.append({
                    "severity": "warning", "code": "collection_unit_unverified",
                    "record_id": f"simple:{scenario['id']}:parameter:harvest_cost_ars_per_kg",
                    "scenario_id": scenario["id"],
                    "message": f"{scenario['name']} · costo de recolección: la unidad no está guardada; se conserva la interpretación histórica por kg hasta que se confirme explícitamente.",
                })
            for key in (
                "personnel_cost_ars_year", "energy_cost_ars_year", "fuel_cost_ars_year", "maintenance_cost_ars_year",
                "transport_cost_ars_year", "inputs_cost_ars_year", "other_cost_ars_year", "capex_ars",
                "working_capital_ars", "harvest_cost_ars_per_kg",
            ):
                value = scenario["parameters"].get(key)
                default = cost_defaults.get(key)
                if not isinstance(value, (int, float)) or not isinstance(default, (int, float)) or default == 0:
                    continue
                ratio = value / default
                if math.isclose(abs(ratio), 1000, rel_tol=1e-9) or math.isclose(abs(ratio), 0.001, rel_tol=1e-9):
                    warnings.append({
                        "severity": "warning", "code": "scale_factor_1000", "record_id": f"simple:{scenario['id']}:parameter:{key}",
                        "scenario_id": scenario["id"],
                        "message": f"{scenario['name']} · {key}: el valor difiere ×1.000 del default técnico vigente; es una señal de escala, no prueba de error y no se aplicó conversión.",
                    })
        warnings.extend(audit["alerts"])
        audit["alerts"] = warnings
        audit["alert_count"] = len(warnings)
        audit["critical_alert_count"] = sum(item["severity"] == "critical" for item in warnings)
        return {
            "project_id": project_id,
            "currency": project["currency"],
            "schema_version": self._data.get("economic_schema_version", 0),
            "records": records,
            "audit": audit,
            "history": [copy.deepcopy(item) for item in self._data.get("economic_history", []) if item.get("project_id") == project_id],
            "migration_log": [copy.deepcopy(item) for item in self._data.get("economic_migrations", []) if item.get("project_id") == project_id],
            "legacy_price_migrations": [copy.deepcopy(item) for item in self._data.get("legacy_price_migrations", []) if item.get("project_id") == project_id],
        }

    @staticmethod
    def _scenario_economic_quality(
        registry: dict[str, Any], scenario_id: str, *binding_kinds: str
    ) -> dict[str, Any]:
        records = [
            record for record in registry["records"]
            if record.get("binding", {}).get("scenario_id") == scenario_id
            and (not binding_kinds or record.get("binding", {}).get("kind") in binding_kinds)
        ]
        audit = audit_economic_records(records, registry["currency"])
        record_ids = {record["id"] for record in records}
        scoped_alerts = [
            item for item in registry["audit"]["alerts"]
            if item.get("record_id") in record_ids or item.get("scenario_id") == scenario_id
        ]
        alerts = audit["alerts"] + [item for item in scoped_alerts if item not in audit["alerts"]]
        return {
            "contract_version": ECONOMIC_CONTRACT_VERSION,
            "complete": audit["complete"],
            "provisional": not audit["complete"] or any(item["severity"] == "critical" for item in alerts),
            "record_count": len(records),
            "status_counts": audit["status_counts"],
            "missing_source_count": audit["missing_source_count"],
            "missing_reference_date_count": audit["missing_reference_date_count"],
            "critical_alert_count": sum(item["severity"] == "critical" for item in alerts),
            "alert_count": len(alerts),
            "alerts": alerts,
            "assumptions": audit["assumptions"],
        }

    def scenario_economic_quality(self, project_id: str, scenario_id: str) -> dict[str, Any]:
        with self._lock:
            self._project(project_id)
            scenario = self._scenario(scenario_id)
            if scenario["project_id"] != project_id:
                raise ValueError("El escenario no pertenece al proyecto indicado.")
            registry = self._economic_registry(project_id)
            return self._scenario_economic_quality(registry, scenario_id, "simple_parameter", "commercial_line")

    def planning_report(self, project_id: str) -> dict[str, Any]:
        state = self.state()
        project = next((item for item in state["projects"] if item["id"] == project_id), None)
        plan = next((item for item in state.get("plans", []) if item["project_id"] == project_id), None)
        if project is None or plan is None:
            raise KeyError("No se encontró el expediente del proyecto.")
        return {
            "report_type": "Expediente técnico-económico AgroFi",
            "generated_at": _now(),
            "project": project,
            "plan": plan,
            "notes": [
                "Planificación preliminar; requiere datos de campo, ingeniería, habilitaciones y cotizaciones verificadas.",
                "Proveedores listados como candidatos no implican relación comercial ni atribución de productos.",
                "La financiación y cualquier referencia de activo son simuladas; no se ejecutó ni confirmó una operación Cardano.",
            ],
        }

    def _project(self, project_id: str) -> dict[str, Any]:
        project = next((item for item in self._data["projects"] if item["id"] == project_id), None)
        if project is None:
            raise KeyError("No se encontró el proyecto.")
        return project

    def _scenario(self, scenario_id: str) -> dict[str, Any]:
        scenario = next((item for item in self._data["scenarios"] if item["id"] == scenario_id), None)
        if scenario is None:
            raise KeyError("No se encontró el escenario.")
        return scenario

    @staticmethod
    def _clean_project(payload: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("El proyecto debe ser un objeto.")
        fields = {
            "name": (140, True),
            "description": (1200, False),
            "location": (180, True),
            "exploitation_type": (100, True),
            "activity": (240, True),
            "campaign_reference": (200, False),
        }
        cleaned: dict[str, Any] = {}
        for key, (max_length, required) in fields.items():
            value = payload.get(key, existing.get(key, "") if existing else "")
            if not isinstance(value, str) or len(value) > max_length or (required and not value.strip()):
                raise ValueError(f"El campo {key} es obligatorio y debe tener hasta {max_length} caracteres.")
            cleaned[key] = value.strip()

        area = payload.get("area_ha", existing.get("area_ha") if existing else None)
        if isinstance(area, bool) or not isinstance(area, (int, float)) or not 0 < area <= 1_000_000:
            raise ValueError("La superficie del proyecto debe ser mayor que 0 y no superar 1.000.000 ha.")
        cleaned["area_ha"] = float(area)
        currency = payload.get("currency", existing.get("currency", "USD") if existing else "USD")
        supported_currencies = ("USD", "USDM", "DJED")
        is_unchanged_legacy_currency = existing and existing.get("currency") == "ARS" and currency == "ARS"
        if currency not in supported_currencies and not is_unchanged_legacy_currency:
            raise ValueError("La moneda de referencia debe ser USD o una stablecoin compatible (USDM o DJED).")
        cleaned["currency"] = currency
        return cleaned

    def add_project(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            project = {"id": _id(), **self._clean_project(payload), "created_at": _now()}
            self._data["projects"].append(project)
            parameters = copy.deepcopy(DEFAULT_PARAMETERS)
            parameters["area_ha"] = project["area_ha"]
            parameters = validate_parameters(parameters)
            self._data["scenarios"].append(
                {
                    "id": _id(),
                    "project_id": project["id"],
                    "name": "Base",
                    "parameters": parameters,
                    "updated_at": _now(),
                    "last_run": None,
                }
            )
            self._data["plans"].append(
                {"project_id": project["id"], "data": default_plan(project["area_ha"]), "updated_at": _now()}
            )
            self._commit()
            return copy.deepcopy(project)

    def create_demo_hackathon_scenario(self, project_id: str) -> tuple[dict[str, Any], bool]:
        """Create an editable copy of Base without changing historical scenarios."""
        with self._lock:
            project = self._project(project_id)
            existing = next((
                item for item in self._data["scenarios"]
                if item["project_id"] == project_id and item["name"] == "Demo Hackathon"
            ), None)
            if existing:
                response = copy.deepcopy(existing)
                response["commercial_profile"] = self._scenario_commercial_profile(response, project)
                return response, False
            source = next((
                item for item in self._data["scenarios"]
                if item["project_id"] == project_id and item["name"].casefold() == "base"
            ), None)
            if source is None:
                source = next((item for item in self._data["scenarios"] if item["project_id"] == project_id), None)
            if source is None:
                raise ValueError("El proyecto no tiene un escenario para copiar.")
            parameters = _demo_economic_parameters(source["parameters"])
            scenario = {
                "id": _id(), "project_id": project_id, "name": "Demo Hackathon",
                "parameters": parameters,
                "commercial_profile": copy.deepcopy(self._scenario_commercial_profile(source, project)),
                "updated_at": _now(), "last_run": None,
            }
            self._data["scenarios"].append(scenario)
            self._commit()
            return copy.deepcopy(scenario), True

    def reset_demo_economic_inputs(self, scenario_id: str) -> dict[str, Any]:
        """Apply explicit Demo assumptions and retain a before/after audit record."""
        with self._lock:
            scenario = self._scenario(scenario_id)
            if scenario["name"] != "Demo Hackathon":
                raise ValueError("Los supuestos económicos solo se pueden restablecer en Demo Hackathon.")
            before_parameters = scenario["parameters"]
            after_parameters = _demo_economic_parameters(before_parameters)
            changed_keys = {
                key for key in set(before_parameters) | set(after_parameters)
                if before_parameters.get(key) != after_parameters.get(key)
            }
            migration = None
            if changed_keys:
                migration = {
                    "id": _id(),
                    "applied_at": _now(),
                    "reason": "Aplicación explícita de supuestos iniciales de Demo Hackathon",
                    "before": {key: copy.deepcopy(before_parameters.get(key)) for key in sorted(changed_keys)},
                    "after": {key: copy.deepcopy(after_parameters.get(key)) for key in sorted(changed_keys)},
                }
                history = scenario.setdefault("economic_migration_history", [])
                history.append(migration)
                scenario["economic_migration_history"] = history[-10:]
                scenario["parameters"] = after_parameters
                scenario["updated_at"] = _now()
                self._commit()
            return {"scenario": copy.deepcopy(scenario), "migration": copy.deepcopy(migration)}

    def tokenization_state(self, project_id: str) -> dict[str, Any]:
        with self._lock:
            self._project(project_id)
            entry = next((item for item in self._data.get("tokenizations", []) if item["project_id"] == project_id), None)
            if entry is None:
                return {"project_id": project_id, "config": None, "issuances": []}
            return copy.deepcopy(entry)

    def save_tokenization_config(self, project_id: str, scenario_id: str, config: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._project(project_id)
            scenario = self._scenario(scenario_id)
            if scenario["project_id"] != project_id:
                raise ValueError("El escenario seleccionado no pertenece al proyecto.")
            entries = self._data.setdefault("tokenizations", [])
            entry = next((item for item in entries if item["project_id"] == project_id), None)
            if entry is None:
                entry = {"project_id": project_id, "config": {}, "issuances": []}
                entries.append(entry)
            entry["scenario_id"] = scenario_id
            entry["config"] = copy.deepcopy(config)
            self._commit()
            return copy.deepcopy(entry)

    def register_token_preparation(
        self, project_id: str, prepare_id: str, scenario_id: str, config: dict[str, Any], prepared: dict[str, Any]
    ) -> dict[str, Any]:
        with self._lock:
            self.save_tokenization_config(project_id, scenario_id, config)
            entry = next(item for item in self._data["tokenizations"] if item["project_id"] == project_id)
            issuance = {
                "prepare_id": prepare_id,
                "status": "prepared",
                "prepared_at": _now(),
                "tx_body_hash": prepared["tx_body_hash"],
                "expected": {key: copy.deepcopy(prepared[key]) for key in (
                    "seed", "asset_id", "asset_unit", "atomic_supply", "explorer_asset_url", "policy_id", "asset_name_hex",
                    "display_supply", "decimals",
                )},
                "scenario_id": scenario_id,
                "tx_hash": None,
                "confirmation": None,
            }
            entry["issuances"].append(issuance)
            entry["issuances"] = entry["issuances"][-20:]
            self._commit()
            return copy.deepcopy(issuance)

    def token_preparation(self, project_id: str, prepare_id: str) -> dict[str, Any]:
        with self._lock:
            entry = self.tokenization_state(project_id)
            issuance = next((item for item in entry["issuances"] if item["prepare_id"] == prepare_id), None)
            if issuance is None:
                raise ValueError("No se encontró la preparación de emisión para este proyecto.")
            return issuance

    def mark_token_submitted(self, project_id: str, prepare_id: str, tx_hash: str) -> dict[str, Any]:
        with self._lock:
            issuance = self.token_preparation(project_id, prepare_id)
            if tx_hash.lower() != issuance["tx_body_hash"].lower():
                raise ValueError("El identificador devuelto por la wallet no coincide con el cuerpo preparado.")
            entry = next(item for item in self._data["tokenizations"] if item["project_id"] == project_id)
            stored = next(item for item in entry["issuances"] if item["prepare_id"] == prepare_id)
            if stored["status"] not in {"prepared", "pending"}:
                raise ValueError("Esta emisión no está en un estado que permita registrar el envío.")
            stored["status"] = "submitted"
            stored["tx_hash"] = tx_hash.lower()
            stored["submitted_at"] = _now()
            stored["confirmation"] = None
            self._commit()
            return copy.deepcopy(stored)

    def record_token_confirmation(self, project_id: str, prepare_id: str, result: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            issuance = self.token_preparation(project_id, prepare_id)
            if result.get("tx_hash", "").lower() != (issuance.get("tx_hash") or "").lower():
                raise ValueError("La consulta de confirmación no corresponde al hash enviado.")
            if result.get("status") not in {"pending", "confirmed", "rejected"}:
                raise ValueError("Estado de confirmación no reconocido.")
            entry = next(item for item in self._data["tokenizations"] if item["project_id"] == project_id)
            stored = next(item for item in entry["issuances"] if item["prepare_id"] == prepare_id)
            stored["status"] = result["status"]
            stored["confirmation"] = copy.deepcopy(result)
            self._commit()
            return copy.deepcopy(stored)

    def update_project(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            project = self._project(project_id)
            project.update(self._clean_project(payload, project))
            self._commit()
            return copy.deepcopy(project)

    def delete_project(self, project_id: str) -> None:
        with self._lock:
            self._project(project_id)
            self._data["projects"] = [item for item in self._data["projects"] if item["id"] != project_id]
            self._data["scenarios"] = [
                item for item in self._data["scenarios"] if item["project_id"] != project_id
            ]
            self._data["plans"] = [item for item in self._data.get("plans", []) if item["project_id"] != project_id]
            self._data["tokenizations"] = [
                item for item in self._data.get("tokenizations", []) if item["project_id"] != project_id
            ]
            self._data["runs"] = [item for item in self._data["runs"] if item.get("project_id") != project_id]
            if "price_migrations" in self._data:
                self._data["price_migrations"] = [
                    item for item in self._data["price_migrations"] if item.get("project_id") != project_id
                ]
            for key in ("economic_metadata",):
                if key in self._data:
                    self._data[key].pop(project_id, None)
            for key in ("economic_history", "economic_migrations", "legacy_price_migrations"):
                if key in self._data:
                    self._data[key] = [item for item in self._data[key] if item.get("project_id") != project_id]
            self._commit()

    def update_plan(self, project_id: str, payload: Any) -> dict[str, Any]:
        with self._lock:
            self._project(project_id)
            plan = next((item for item in self._data["plans"] if item["project_id"] == project_id), None)
            if plan is None:
                plan = {"project_id": project_id, "data": default_plan(self._project(project_id)["area_ha"])}
                self._data["plans"].append(plan)
            plan["data"] = validate_plan(payload)
            plan["updated_at"] = _now()
            self._commit()
            return copy.deepcopy(plan)

    def update_economic_record(self, project_id: str, record_id: str, payload: Any, reason: Any) -> dict[str, Any]:
        with self._lock:
            project = self._project(project_id)
            if not isinstance(reason, str) or not reason.strip() or len(reason.strip()) > 500:
                raise ValueError("Indicá un motivo de modificación de hasta 500 caracteres.")
            registry = self._economic_registry(project_id)
            before = next((item for item in registry["records"] if item["id"] == record_id), None)
            if before is None:
                raise ValueError("El parámetro económico ya no existe o no pertenece a este proyecto.")
            if not isinstance(payload, dict) or payload.get("id") != record_id:
                raise ValueError("El identificador del parámetro no coincide.")
            merged = copy.deepcopy(payload)
            merged["binding"] = copy.deepcopy(before["binding"])
            merged["allowed_units"] = copy.deepcopy(before["allowed_units"])
            for key in ("calculation_value", "calculation_unit", "conversion"):
                merged.pop(key, None)
            after_input = validate_economic_record(merged, project["currency"])
            if after_input["status"] == "validated" and (not after_input["source"] or not after_input["reference_date"]):
                raise ValueError("Un parámetro validado requiere fuente y fecha de referencia.")
            if before["binding"].get("kind") == "commercial_line":
                if after_input["unit"].rsplit("/", 1)[-1] not in {"kg", "t"}:
                    raise ValueError("La cotización debe expresarse por kg o tonelada.")
                if after_input["unit"].split("/", 1)[0] != after_input["currency"]:
                    raise ValueError("La moneda del registro debe coincidir con la moneda de la unidad del precio.")
            elif after_input["unit"] not in before["allowed_units"]:
                raise ValueError("La unidad seleccionada no es compatible con el parámetro original.")
            if after_input["currency"] != before["currency"] and before["binding"].get("kind") != "commercial_line":
                raise ValueError("Este parámetro no permite cambiar de moneda.")
            is_collection_tariff = before["binding"].get("parameter_key") == "harvest_cost_ars_per_kg"
            if after_input["period"] != before["period"] and not is_collection_tariff:
                raise ValueError("El período del parámetro no puede cambiarse sin redefinir su modelo de cálculo.")

            snapshot = copy.deepcopy(self._data)
            try:
                self._apply_economic_record(project_id, after_input)
                metadata = self._data.setdefault("economic_metadata", {}).setdefault(project_id, {})
                metadata[record_id] = {
                    key: copy.deepcopy(after_input[key])
                    for key in ("scope", "source", "reference_date", "status", "includes", "excludes", "notes")
                }
                current = next(
                    item for item in self._economic_registry(project_id)["records"] if item["id"] == record_id
                )
                backup_name = self._persist_economic_change(project_id, "record_updated")
                history = self._data["economic_history"]
                history.append({
                    "id": _id(), "project_id": project_id, "record_id": record_id,
                    "changed_at": _now(), "reason": reason.strip(), "action": "updated",
                    "before": copy.deepcopy(before), "after": copy.deepcopy(current), "backup": backup_name,
                })
                self._commit()
                return {"record": copy.deepcopy(current), "registry": self._economic_registry(project_id)}
            except Exception:
                self._data = snapshot
                raise

    def revert_economic_record(self, project_id: str, history_id: str) -> dict[str, Any]:
        with self._lock:
            project = self._project(project_id)
            history = next((
                item for item in reversed(self._data.get("economic_history", []))
                if item.get("id") == history_id and item.get("project_id") == project_id
            ), None)
            if history is None:
                raise ValueError("No se encontró el cambio económico para revertir.")
            registry = self._economic_registry(project_id)
            current = next((item for item in registry["records"] if item["id"] == history["record_id"]), None)
            if current is None or self._economic_record_signature(current) != self._economic_record_signature(history["after"]):
                raise ValueError("El registro cambió después de esta edición; no se revierte para evitar sobrescribir cambios posteriores.")
            target = copy.deepcopy(history["before"])
            snapshot = copy.deepcopy(self._data)
            try:
                self._apply_economic_record(project_id, target)
                if target.get("binding", {}).get("kind") == "commercial_line" and target["binding"].get("ephemeral_profile"):
                    scenario = self._scenario(target["binding"]["scenario_id"])
                    scenario.pop("commercial_profile", None)
                metadata = self._data.setdefault("economic_metadata", {}).setdefault(project_id, {})
                metadata[target["id"]] = {
                    key: copy.deepcopy(target[key])
                    for key in ("scope", "source", "reference_date", "status", "includes", "excludes", "notes")
                }
                restored = next(item for item in self._economic_registry(project_id)["records"] if item["id"] == target["id"])
                backup_name = self._persist_economic_change(project_id, "record_reverted")
                self._data["economic_history"].append({
                    "id": _id(), "project_id": project_id, "record_id": target["id"],
                    "changed_at": _now(), "reason": f"Reversión del cambio {history_id}", "action": "reverted",
                    "before": copy.deepcopy(current), "after": copy.deepcopy(restored), "backup": backup_name,
                    "reverts": history_id,
                })
                self._commit()
                return {"record": copy.deepcopy(restored), "registry": self._economic_registry(project_id)}
            except Exception:
                self._data = snapshot
                raise

    def preview_legacy_price_migration(self, project_id: str, units: Any = None) -> dict[str, Any]:
        with self._lock:
            project = self._project(project_id)
            if units is None:
                units = {}
            if not isinstance(units, dict):
                raise ValueError("Las unidades explícitas deben enviarse como objeto por escenario y producto.")
            products = {
                "flour": ("flour_price", "flour_price_unit", "flour_price_per_kg"),
                "seeds": ("seed_price", "seed_price_unit", "seed_price_per_kg"),
                "byproducts": ("byproduct_price", "byproduct_price_unit", "byproduct_price_per_kg"),
            }
            rows = []
            for scenario in self._data["scenarios"]:
                if scenario["project_id"] != project_id:
                    continue
                profile = self._scenario_commercial_profile(scenario, project)
                parameters = scenario["parameters"]
                for product, (price_key, unit_key, legacy_key) in products.items():
                    value = parameters.get(price_key, parameters.get(legacy_key))
                    if value is None:
                        continue
                    supplied = units.get(scenario["id"], {}).get(product) if isinstance(units.get(scenario["id"]), dict) else None
                    source_unit = parameters.get(unit_key) if unit_key in parameters else supplied
                    record = next(line for line in profile["lines"] if line["product_key"] == product)
                    if source_unit not in {"kg", "t"}:
                        rows.append({
                            "scenario_id": scenario["id"], "scenario_name": scenario["name"], "product_key": product,
                            "legacy_value": value, "unit": None, "needs_explicit_unit": True,
                            "profile_value": record["price_value"], "profile_unit": record["price_unit"],
                            "status": "ambiguous_unit",
                        })
                        continue
                    legacy_per_kg = convert_quantity(value, f"{project['currency']}/{source_unit}", f"{project['currency']}/kg")
                    profile_per_kg = record["price_per_kg_normalized"]
                    rows.append({
                        "scenario_id": scenario["id"], "scenario_name": scenario["name"], "product_key": product,
                        "legacy_value": value, "unit": source_unit, "needs_explicit_unit": False,
                        "profile_value": record["price_value"], "profile_unit": record["price_unit"],
                        "legacy_normalized_per_kg": legacy_per_kg, "profile_normalized_per_kg": profile_per_kg,
                        "status": "aligned" if math.isclose(legacy_per_kg, profile_per_kg, rel_tol=1e-9, abs_tol=1e-9) else "divergent",
                    })
            return {"project_id": project_id, "currency": project["currency"], "rows": rows}

    def apply_legacy_price_migration(self, project_id: str, units: Any, reason: Any) -> dict[str, Any]:
        with self._lock:
            if not isinstance(reason, str) or not reason.strip() or len(reason.strip()) > 500:
                raise ValueError("Indicá un motivo de migración de hasta 500 caracteres.")
            preview = self.preview_legacy_price_migration(project_id, units)
            if any(row["needs_explicit_unit"] for row in preview["rows"]):
                raise ValueError("Hay precios heredados sin unidad; indicá kg o t para cada escenario y producto ambiguo.")
            changed_rows = [row for row in preview["rows"] if row["status"] == "divergent"]
            if not changed_rows:
                return {"migration": {"status": "no_changes", "rows": preview["rows"]}}
            project = self._project(project_id)
            snapshot = copy.deepcopy(self._data)
            try:
                migration_id = _id()
                before_profiles = {}
                after_profiles = {}
                for scenario in self._data["scenarios"]:
                    if scenario["project_id"] != project_id:
                        continue
                    relevant = [row for row in changed_rows if row["scenario_id"] == scenario["id"]]
                    if not relevant:
                        continue
                    before_profiles[scenario["id"]] = copy.deepcopy(scenario.get("commercial_profile"))
                    profile = self._scenario_commercial_profile(scenario, project)
                    for row in relevant:
                        line = next(item for item in profile["lines"] if item["product_key"] == row["product_key"])
                        line.update({
                            "price_value": row["legacy_value"], "price_unit": row["unit"], "currency": project["currency"],
                            "status": "estimate", "source": "", "counterparty": "", "quote_date": "", "source_url": "",
                            "fx_to_project": 1, "fx_date": "", "fx_source": "",
                        })
                    scenario["commercial_profile"] = validate_commercial_profile(profile, project["currency"])
                    scenario["updated_at"] = _now()
                    after_profiles[scenario["id"]] = copy.deepcopy(scenario["commercial_profile"])
                backup_name = self._persist_economic_change(project_id, "legacy_prices_explicitly_migrated")
                migration = {
                    "id": migration_id, "project_id": project_id, "changed_at": _now(),
                    "reason": reason.strip(), "action": "legacy_prices_migrated", "rows": changed_rows,
                    "before_profiles": before_profiles, "after_profiles": after_profiles, "backup": backup_name,
                    "reversible": True,
                }
                self._data.setdefault("legacy_price_migrations", []).append(migration)
                self._commit()
                return {"migration": copy.deepcopy(migration), "registry": self._economic_registry(project_id)}
            except Exception:
                self._data = snapshot
                raise

    def revert_legacy_price_migration(self, project_id: str, migration_id: str) -> dict[str, Any]:
        with self._lock:
            migration = next((
                item for item in reversed(self._data.get("legacy_price_migrations", []))
                if item.get("id") == migration_id and item.get("project_id") == project_id and item.get("action") == "legacy_prices_migrated"
            ), None)
            if migration is None:
                raise ValueError("No se encontró la migración de precios heredados.")
            for scenario_id, expected in migration["after_profiles"].items():
                scenario = self._scenario(scenario_id)
                if scenario.get("commercial_profile") != expected:
                    raise ValueError("El perfil comercial cambió después de la migración; no se revierte para preservar la edición nueva.")
            snapshot = copy.deepcopy(self._data)
            try:
                for scenario_id, previous in migration["before_profiles"].items():
                    scenario = self._scenario(scenario_id)
                    if previous is None:
                        scenario.pop("commercial_profile", None)
                    else:
                        scenario["commercial_profile"] = copy.deepcopy(previous)
                    scenario["updated_at"] = _now()
                backup_name = self._persist_economic_change(project_id, "legacy_prices_migration_reverted")
                self._data.setdefault("legacy_price_migrations", []).append({
                    "id": _id(), "project_id": project_id, "changed_at": _now(),
                    "reason": f"Reversión de {migration_id}", "action": "legacy_prices_migration_reverted",
                    "reverts": migration_id, "backup": backup_name, "reversible": False,
                })
                self._commit()
                return {"migration": copy.deepcopy(migration), "registry": self._economic_registry(project_id)}
            except Exception:
                self._data = snapshot
                raise

    @staticmethod
    def _economic_record_signature(record: dict[str, Any]) -> tuple[Any, ...]:
        return tuple(
            json.dumps(record.get(key), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            for key in ("value", "unit", "currency", "period", "scope", "source", "reference_date", "status", "includes", "excludes", "notes", "fx_to_project", "fx_date", "fx_source", "quality", "presentation", "market", "destination", "counterparty", "country", "minimum_volume_kg", "terms", "source_url", "certification_url", "commercial_status")
        )

    def _apply_economic_record(self, project_id: str, record: dict[str, Any]) -> None:
        binding = record["binding"]
        kind = binding.get("kind")
        if kind == "simple_parameter":
            scenario = self._scenario(binding["scenario_id"])
            if scenario["project_id"] != project_id:
                raise ValueError("El parámetro simple pertenece a otro proyecto.")
            parameters = copy.deepcopy(scenario["parameters"])
            parameters[binding["parameter_key"]] = record["value"]
            if binding["parameter_key"] == "harvest_cost_ars_per_kg":
                unit = record["unit"].rsplit("/", 1)[-1]
                parameters["collection_cost_unit"] = "jornada" if unit == "day" else unit
            scenario["parameters"] = validate_parameters(parameters)
            scenario["updated_at"] = _now()
            return
        if kind == "commercial_line":
            scenario = self._scenario(binding["scenario_id"])
            if scenario["project_id"] != project_id:
                raise ValueError("La cotización pertenece a otro proyecto.")
            project = self._project(project_id)
            profile = self._scenario_commercial_profile(scenario, project)
            line = next((item for item in profile["lines"] if item["id"] == binding["line_id"]), None)
            if line is None:
                raise ValueError("La línea comercial fue reemplazada; volvé a cargar el registro.")
            commercial_status = record.get("commercial_status") or {
                "validated": "verified", "estimated": "estimate", "pending": "requested", "observed": "estimate",
            }[record["status"]]
            if commercial_status not in {"estimate", "requested", "quoted", "verified"}:
                raise ValueError("El estado comercial de la línea no es válido.")
            canonical_status = {"verified": "validated", "quoted": "estimated", "estimate": "estimated", "requested": "pending"}[commercial_status]
            if record.get("status") != canonical_status:
                raise ValueError("El estado de validación y el estado de la cotización deben coincidir.")
            if commercial_status == "verified" and not record.get("source_url"):
                raise ValueError("Un precio validado requiere el enlace documental de la cotización.")
            line.update({
                "price_value": record["value"], "price_unit": record["unit"].rsplit("/", 1)[-1],
                "currency": record["currency"], "quality": record.get("quality", line["quality"]),
                "market": record.get("market", line["market"]), "presentation": record.get("presentation", ""),
                "source": record["source"], "quote_date": record["reference_date"],
                "counterparty": record.get("counterparty", ""), "country": record.get("country", ""),
                "minimum_volume_kg": record.get("minimum_volume_kg", 0), "terms": record.get("terms", ""),
                "source_url": record.get("source_url", ""), "certification_url": record.get("certification_url", ""),
                "fx_to_project": record.get("fx_to_project"), "fx_date": record.get("fx_date", ""),
                "fx_source": record.get("fx_source", ""),
                "status": commercial_status,
            })
            scenario["commercial_profile"] = validate_commercial_profile(profile, project["currency"])
            scenario["updated_at"] = _now()
            return
        if kind == "plan_input":
            plan = next((item for item in self._data.get("plans", []) if item["project_id"] == project_id), None)
            if plan is None or binding.get("project_id") != project_id:
                raise ValueError("No existe el plan asociado a este parámetro.")
            scenario = next((item for item in plan["data"]["scenarios"] if item["id"] == binding["scenario_id"]), None)
            if scenario is None:
                raise ValueError("El escenario paramétrico ya no existe.")
            self._set_economic_path(scenario["economic_inputs"], binding, record["value"])
            metadata_path = dict(binding)
            metadata_path["path"] = binding.get("metadata_path", binding["path"][:-1])
            target = self._get_economic_path(scenario["economic_inputs"], metadata_path)
            status_label = {"validated": "Validado", "estimated": "Estimado", "pending": "Pendiente", "observed": "Estimado"}[record["status"]]
            target["source"] = record["source"]
            target["date"] = record["reference_date"]
            target["status"] = status_label
            plan["data"] = validate_plan(plan["data"])
            plan["updated_at"] = _now()
            return
        raise ValueError("El registro no tiene un vínculo de edición reconocido.")

    @staticmethod
    def _get_economic_path(root: Any, binding: dict[str, Any]) -> Any:
        current = root
        entry_id = binding.get("entry_id")
        for part in binding["path"]:
            if isinstance(current, list):
                match = next((index for index, item in enumerate(current) if entry_id and isinstance(item, dict) and item.get("id") == entry_id), None)
                if entry_id and match is None:
                    raise ValueError("El elemento del parámetro fue eliminado; actualizá el registro antes de editarlo.")
                index = match if match is not None else int(part)
                current = current[index]
            else:
                current = current[part]
        return current

    @classmethod
    def _set_economic_path(cls, root: Any, binding: dict[str, Any], value: Any) -> None:
        path = binding["path"]
        if not path:
            raise ValueError("La ruta del parámetro económico está vacía.")
        parent_binding = dict(binding)
        parent_binding["path"] = path[:-1]
        parent = cls._get_economic_path(root, parent_binding)
        key = path[-1]
        if isinstance(parent, list):
            entry_id = binding.get("entry_id")
            match = next((index for index, item in enumerate(parent) if entry_id and isinstance(item, dict) and item.get("id") == entry_id), None)
            if entry_id and match is None:
                raise ValueError("El elemento del parámetro fue eliminado; actualizá el registro antes de editarlo.")
            index = match if match is not None else int(key)
            parent[index] = value
        else:
            parent[key] = value

    def _persist_economic_change(self, project_id: str, reason: str) -> str:
        backup_name = ""
        if self.path.is_file():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup = self.path.with_name(f"{self.path.name}.economic-backup-{stamp}")
            shutil.copy2(self.path, backup)
            backup_name = backup.name
        old_version = self._data.get("economic_schema_version", 0)
        self._data["economic_schema_version"] = ECONOMIC_CONTRACT_VERSION
        self._data.setdefault("economic_metadata", {})
        self._data.setdefault("economic_history", [])
        self._data.setdefault("economic_migrations", [])
        if old_version != ECONOMIC_CONTRACT_VERSION:
            self._data["economic_migrations"].append({
                "id": _id(), "project_id": project_id, "from_version": old_version,
                "to_version": ECONOMIC_CONTRACT_VERSION, "changed_at": _now(), "reason": reason,
                "backup": backup_name, "financial_values_changed": False,
            })
        return backup_name

    def create_scenario(
        self, project_id: str, name: str, parameters: Any = None, commercial_profile: Any = None
    ) -> dict[str, Any]:
        with self._lock:
            project = self._project(project_id)
            if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
                raise ValueError("El nombre del escenario es obligatorio (máximo 100 caracteres).")
            if parameters is None:
                parameters = copy.deepcopy(DEFAULT_PARAMETERS)
                parameters["area_ha"] = project["area_ha"]
            validated_parameters = validate_parameters(parameters)
            if "collection_cost_unit" not in parameters:
                validated_parameters.pop("collection_cost_unit", None)
            profile = (
                validate_commercial_profile(commercial_profile, project["currency"])
                if commercial_profile is not None
                else default_commercial_profile(validated_parameters, project["currency"])
            )
            scenario = {
                "id": _id(),
                "project_id": project_id,
                "name": name.strip(),
                "parameters": validated_parameters,
                "commercial_profile": profile,
                "updated_at": _now(),
                "last_run": None,
            }
            self._data["scenarios"].append(scenario)
            self._commit()
            response = copy.deepcopy(scenario)
            response["commercial_profile"] = profile
            return response

    def update_scenario(
        self, scenario_id: str, name: str, parameters: Any, commercial_profile: Any = None
    ) -> dict[str, Any]:
        with self._lock:
            scenario = self._scenario(scenario_id)
            project = self._project(scenario["project_id"])
            if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
                raise ValueError("El nombre del escenario es obligatorio (máximo 100 caracteres).")
            validated_parameters = validate_parameters(parameters)
            if (
                "collection_cost_unit" not in parameters
                and "collection_cost_unit" not in scenario["parameters"]
            ):
                validated_parameters.pop("collection_cost_unit", None)
            if commercial_profile is not None:
                scenario["commercial_profile"] = validate_commercial_profile(
                    commercial_profile, project["currency"]
                )
            scenario["name"] = name.strip()
            scenario["parameters"] = validated_parameters
            scenario["updated_at"] = _now()
            self._commit()
            return copy.deepcopy(scenario)

    def duplicate_scenario(self, scenario_id: str) -> dict[str, Any]:
        with self._lock:
            original = self._scenario(scenario_id)
            project = self._project(original["project_id"])
            duplicate = {
                "id": _id(),
                "project_id": original["project_id"],
                "name": f"{original['name']} (copia)"[:100],
                "parameters": copy.deepcopy(original["parameters"]),
                "updated_at": _now(),
                "last_run": None,
            }
            if "commercial_profile" in original:
                duplicate["commercial_profile"] = copy.deepcopy(original["commercial_profile"])
            self._data["scenarios"].append(duplicate)
            self._commit()
            response = copy.deepcopy(duplicate)
            response["commercial_profile"] = self._scenario_commercial_profile(
                response, self._project(response["project_id"])
            )
            return response

    def delete_scenario(self, scenario_id: str) -> None:
        with self._lock:
            scenario = self._scenario(scenario_id)
            project_scenarios = [item for item in self._data["scenarios"] if item["project_id"] == scenario["project_id"]]
            if len(project_scenarios) <= 1:
                raise ValueError("Cada proyecto debe conservar al menos un escenario.")
            self._data["scenarios"] = [item for item in self._data["scenarios"] if item["id"] != scenario_id]
            self._commit()

    def run_scenario(self, scenario_id: str) -> dict[str, Any]:
        with self._lock:
            scenario = self._scenario(scenario_id)
            project = self._project(scenario["project_id"])
            profile = self._scenario_commercial_profile(scenario, project)
            result = simulate_commercial(scenario["parameters"], profile, project["currency"])
            result["economic_quality"] = self.scenario_economic_quality(project["id"], scenario["id"])
            run = {
                "id": _id(),
                "project_id": project["id"],
                "project_name": project["name"],
                "scenario_id": scenario["id"],
                "scenario_name": scenario["name"],
                "currency": project["currency"],
                "created_at": _now(),
                "parameters": copy.deepcopy(scenario["parameters"]),
                "commercial_profile": profile,
                "economic_quality": copy.deepcopy(result["economic_quality"]),
                "price_migration_history": [
                    copy.deepcopy(record)
                    for record in self._data.get("price_migrations", [])
                    if record.get("project_id") == project["id"]
                    and any(change.get("scenario_id") == scenario["id"] for change in record.get("changes", []))
                ],
                "result": result,
            }
            scenario["last_run"] = run["created_at"]
            self._data["runs"].insert(0, run)
            del self._data["runs"][100:]
            self._commit()
            return copy.deepcopy(run)

    def scenario_report(self, scenario_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        with self._lock:
            scenario = copy.deepcopy(self._scenario(scenario_id))
            project = copy.deepcopy(self._project(scenario["project_id"]))
            scenario["commercial_profile"] = self._scenario_commercial_profile(scenario, project)
            scenario["economic_quality"] = self.scenario_economic_quality(project["id"], scenario_id)
            scenario["price_migration_history"] = [
                copy.deepcopy(record)
                for record in self._data.get("price_migrations", [])
                if record.get("project_id") == project["id"]
                and any(change.get("scenario_id") == scenario_id for change in record.get("changes", []))
            ]
            return scenario, project

    def price_analysis(
        self,
        project_id: str,
        selected_scenario_id: str,
        custom_cases: Any = None,
        target_rates: Any = None,
    ) -> dict[str, Any]:
        with self._lock:
            project = copy.deepcopy(self._project(project_id))
            scenarios = [
                copy.deepcopy(scenario)
                for scenario in self._data["scenarios"]
                if scenario["project_id"] == project_id
            ]
            for scenario in scenarios:
                scenario["commercial_profile"] = self._scenario_commercial_profile(scenario, project)
        return run_price_analysis(
            scenarios,
            selected_scenario_id,
            project["currency"],
            custom_cases,
            target_rates,
        )

    @staticmethod
    def _is_price_unit_correction_candidate(value: Any, unit: Any, expected: float) -> bool:
        return (
            not isinstance(value, bool)
            and isinstance(value, (int, float))
            and math.isfinite(value)
            and math.isclose(value, expected, rel_tol=0.0, abs_tol=1e-9)
            and unit == "kg"
        )

    def preview_price_unit_correction(self, project_id: str) -> dict[str, Any]:
        """List exact eligible USD/kg values without changing saved scenario data."""
        parameter_fields = {
            "flour": ("flour_price", "flour_price_unit"),
            "seeds": ("seed_price", "seed_price_unit"),
            "byproducts": ("byproduct_price", "byproduct_price_unit"),
        }
        with self._lock:
            project = self._project(project_id)
            if project["currency"] != "USD":
                raise ValueError("La migración de unidad solo aplica a proyectos denominados en USD.")
            if any(
                record.get("project_id") == project_id and record.get("status") == "applied"
                for record in self._data.get("price_migrations", [])
            ):
                raise ValueError("Ya hay una corrección de unidad activa para este proyecto; revertíla antes de aplicar otra.")

            candidates = []
            for scenario in self._data["scenarios"]:
                if scenario["project_id"] != project_id:
                    continue
                for product_key, expected in HYPOTHESIS_USD_PER_TONNE.items():
                    price_key, unit_key = parameter_fields[product_key]
                    parameters = scenario["parameters"]
                    value, unit = parameters.get(price_key), parameters.get(unit_key)
                    if self._is_price_unit_correction_candidate(value, unit, expected):
                        candidates.append(
                            {
                                "scenario_id": scenario["id"],
                                "scenario_name": scenario["name"],
                                "target": "parameter",
                                "product_key": product_key,
                                "before": {"value": value, "unit": unit},
                                "after": {"value": value, "unit": "t"},
                                "normalized_usd_per_kg": value / 1000,
                            }
                        )
                profile = self._scenario_commercial_profile(scenario, project)
                for line in profile["lines"]:
                    expected = HYPOTHESIS_USD_PER_TONNE.get(line["product_key"])
                    if (
                        expected is None
                        or line["currency"] != "USD"
                        or not self._is_price_unit_correction_candidate(
                            line.get("price_value"), line.get("price_unit"), expected
                        )
                    ):
                        continue
                    candidates.append(
                        {
                            "scenario_id": scenario["id"],
                            "scenario_name": scenario["name"],
                            "target": "commercial_line",
                            "product_key": line["product_key"],
                            "before": {"value": line["price_value"], "unit": line["price_unit"]},
                            "after": {"value": line["price_value"], "unit": "t"},
                            "normalized_usd_per_kg": line["price_value"] / 1000,
                        }
                    )
            return {
                "status": "preview",
                "changed_lines": sum(item["target"] == "commercial_line" for item in candidates),
                "changed_parameters": sum(item["target"] == "parameter" for item in candidates),
                "changes": candidates,
            }

    def apply_price_unit_correction(self, project_id: str) -> dict[str, Any]:
        """Explicitly correct the known USD/kg mislabels while retaining an undo record."""
        parameter_fields = {
            "flour": ("flour_price", "flour_price_unit"),
            "seeds": ("seed_price", "seed_price_unit"),
            "byproducts": ("byproduct_price", "byproduct_price_unit"),
        }
        with self._lock:
            project = self._project(project_id)
            if project["currency"] != "USD":
                raise ValueError("La migración de unidad solo aplica a proyectos denominados en USD.")
            history = self._data.setdefault("price_migrations", [])
            if any(
                record.get("project_id") == project_id and record.get("status") == "applied"
                for record in history
            ):
                raise ValueError("Ya hay una corrección de unidad activa para este proyecto; revertíla antes de aplicar otra.")

            changes = []
            changed_scenarios = set()
            for scenario in self._data["scenarios"]:
                if scenario["project_id"] != project_id:
                    continue

                profile = self._scenario_commercial_profile(scenario, project)
                profile_changed = False
                for product_key, expected in HYPOTHESIS_USD_PER_TONNE.items():
                    price_key, unit_key = parameter_fields[product_key]
                    parameters = scenario["parameters"]
                    if self._is_price_unit_correction_candidate(
                        parameters.get(price_key), parameters.get(unit_key), expected
                    ):
                        before = {"value": parameters[price_key], "unit": parameters[unit_key]}
                        parameters[unit_key] = "t"
                        changes.append(
                            {
                                "scenario_id": scenario["id"],
                                "scenario_name": scenario["name"],
                                "target": "parameter",
                                "product_key": product_key,
                                "key": price_key,
                                "unit_key": unit_key,
                                "before": before,
                                "after": {"value": before["value"], "unit": "t"},
                            }
                        )
                        changed_scenarios.add(scenario["id"])

                for line in profile["lines"]:
                    expected = HYPOTHESIS_USD_PER_TONNE.get(line["product_key"])
                    if (
                        expected is None
                        or line["currency"] != "USD"
                        or not self._is_price_unit_correction_candidate(
                            line.get("price_value"), line.get("price_unit"), expected
                        )
                    ):
                        continue
                    before = {"value": line["price_value"], "unit": line["price_unit"]}
                    line["price_unit"] = "t"
                    changes.append(
                        {
                            "scenario_id": scenario["id"],
                            "scenario_name": scenario["name"],
                            "target": "commercial_line",
                            "product_key": line["product_key"],
                            "line_id": line["id"],
                            "before": before,
                            "after": {"value": before["value"], "unit": "t"},
                        }
                    )
                    profile_changed = True
                    changed_scenarios.add(scenario["id"])

                if profile_changed:
                    scenario["commercial_profile"] = validate_commercial_profile(profile, project["currency"])

            if not changes:
                return {"status": "no_changes", "changed_lines": 0, "changed_parameters": 0, "changes": []}

            for scenario in self._data["scenarios"]:
                if scenario["id"] in changed_scenarios:
                    scenario["updated_at"] = _now()
            migration = {
                "id": _id(),
                "project_id": project_id,
                "status": "applied",
                "applied_at": _now(),
                "reverted_at": None,
                "mapping": {
                    key: {"source_value": value, "source_unit": "kg", "corrected_value": value, "corrected_unit": "t", "normalized_usd_per_kg": value / 1000}
                    for key, value in HYPOTHESIS_USD_PER_TONNE.items()
                },
                "changed_lines": sum(change["target"] == "commercial_line" for change in changes),
                "changed_parameters": sum(change["target"] == "parameter" for change in changes),
                "changes": changes,
            }
            history.append(migration)
            self._commit()
            return copy.deepcopy(migration)

    def revert_price_unit_correction(self, project_id: str) -> dict[str, Any]:
        """Restore the previous units only when no migrated price was edited afterward."""
        with self._lock:
            self._project(project_id)
            history = self._data.setdefault("price_migrations", [])
            migration = next(
                (
                    record
                    for record in reversed(history)
                    if record.get("project_id") == project_id and record.get("status") == "applied"
                ),
                None,
            )
            if migration is None:
                raise ValueError("No hay una corrección de unidad activa para revertir.")

            scenarios = {scenario["id"]: scenario for scenario in self._data["scenarios"]}
            profiles = {}
            conflicts = []
            for change in migration["changes"]:
                scenario = scenarios.get(change["scenario_id"])
                if scenario is None:
                    conflicts.append(change["scenario_name"])
                    continue
                if change["target"] == "parameter":
                    current_value = scenario["parameters"].get(change["key"])
                    current_unit = scenario["parameters"].get(change["unit_key"])
                else:
                    if scenario["id"] not in profiles:
                        profiles[scenario["id"]] = self._scenario_commercial_profile(
                            scenario, self._project(scenario["project_id"])
                        )
                    line = next(
                        (
                            item
                            for item in profiles[scenario["id"]]["lines"]
                            if item["id"] == change["line_id"]
                        ),
                        None,
                    )
                    current_value = line.get("price_value") if line else None
                    current_unit = line.get("price_unit") if line else None
                expected = change["after"]
                same_value = (
                    not isinstance(current_value, bool)
                    and isinstance(current_value, (int, float))
                    and math.isclose(current_value, expected["value"], rel_tol=0.0, abs_tol=1e-9)
                )
                if not same_value or current_unit != expected["unit"]:
                    conflicts.append(f"{change['scenario_name']} · {change['product_key']}")

            if conflicts:
                names = ", ".join(dict.fromkeys(conflicts))
                raise ValueError(f"No se puede revertir: el precio o unidad cambió después de la migración ({names}).")

            changed_scenarios = set()
            for change in reversed(migration["changes"]):
                scenario = scenarios[change["scenario_id"]]
                if change["target"] == "parameter":
                    scenario["parameters"][change["key"]] = change["before"]["value"]
                    scenario["parameters"][change["unit_key"]] = change["before"]["unit"]
                else:
                    line = next(
                        item
                        for item in profiles[scenario["id"]]["lines"]
                        if item["id"] == change["line_id"]
                    )
                    line["price_value"] = change["before"]["value"]
                    line["price_unit"] = change["before"]["unit"]
                    scenario["commercial_profile"] = validate_commercial_profile(
                        profiles[scenario["id"]], self._project(scenario["project_id"])["currency"]
                    )
                changed_scenarios.add(scenario["id"])
            for scenario_id in changed_scenarios:
                scenarios[scenario_id]["updated_at"] = _now()
            migration["status"] = "reverted"
            migration["reverted_at"] = _now()
            self._commit()
            return copy.deepcopy(migration)

    def create_unit_hypothesis_scenarios(self, project_id: str) -> dict[str, Any]:
        with self._lock:
            project = self._project(project_id)
            originals = [
                scenario
                for scenario in self._data["scenarios"]
                if scenario["project_id"] == project_id and not scenario.get("price_analysis")
            ]
            created = []
            already_present = 0
            for original in originals:
                for unit, suffix in (("t", "hipótesis USD/t"), ("kg", "equivalencia USD/kg")):
                    exists = any(
                        scenario.get("price_analysis", {}).get("kind") == "unit_hypothesis"
                        and scenario["price_analysis"].get("source_scenario_id") == original["id"]
                        and scenario["price_analysis"].get("unit") == unit
                        for scenario in self._data["scenarios"]
                        if scenario["project_id"] == project_id
                    )
                    if exists:
                        already_present += 1
                        continue
                    profile = make_unit_hypothesis_profile(
                        self._scenario_commercial_profile(original, project), project["currency"], unit
                    )
                    scenario = {
                        "id": _id(),
                        "project_id": project_id,
                        "name": f"{original['name']} · {suffix}"[:100],
                        "parameters": copy.deepcopy(original["parameters"]),
                        "commercial_profile": profile,
                        "price_analysis": {
                            "kind": "unit_hypothesis",
                            "source_scenario_id": original["id"],
                            "source_scenario_name": original["name"],
                            "unit": unit,
                            "source_note": "Copia independiente; valores de prueba sin cotización comercial validada.",
                        },
                        "updated_at": _now(),
                        "last_run": None,
                    }
                    self._data["scenarios"].append(scenario)
                    created.append(copy.deepcopy(scenario))
            if created:
                self._commit()
            return {"created": created, "already_present": already_present}

    def create_price_scenario(self, source_scenario_id: str, name: str, prices: Any) -> dict[str, Any]:
        with self._lock:
            source = self._scenario(source_scenario_id)
            project = self._project(source["project_id"])
            if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
                raise ValueError("El nombre del escenario es obligatorio (máximo 100 caracteres).")
            profile = make_price_profile(
                self._scenario_commercial_profile(source, project),
                prices,
                project["currency"],
                f"Escenario alternativo {name.strip()}; estimación sin cotización validada.",
            )
            scenario = {
                "id": _id(),
                "project_id": source["project_id"],
                "name": name.strip(),
                "parameters": copy.deepcopy(source["parameters"]),
                "commercial_profile": profile,
                "price_analysis": {
                    "kind": "custom",
                    "source_scenario_id": source["id"],
                    "source_scenario_name": source["name"],
                    "source_note": "Copia independiente; precios configurados para sensibilidad y sin cotización validada.",
                },
                "updated_at": _now(),
                "last_run": None,
            }
            self._data["scenarios"].append(scenario)
            self._commit()
            return copy.deepcopy(scenario)

    def saved_run(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            run = next((item for item in self._data["runs"] if item["id"] == run_id), None)
            if run is None:
                raise KeyError("No se encontró la simulación guardada.")
            return copy.deepcopy(run)