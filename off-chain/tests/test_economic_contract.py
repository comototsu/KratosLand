from __future__ import annotations

import copy
import json
import threading
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen

import pytest

from agroyield.economic_contract import (
    audit_economic_records,
    conversion_trace,
    convert_quantity,
    validate_economic_record,
)
from agroyield.store import AgroYieldStore
from agroyield.server import make_handler


def _record(**overrides):
    record = {
        "id": "test:cost", "category": "opex", "name": "Costo anual", "value": 12,
        "unit": "USD/year", "currency": "USD", "period": "year", "scope": "Planta · año",
        "source": "", "reference_date": "", "status": "pending", "includes": [], "excludes": [], "notes": "",
    }
    record.update(overrides)
    return record


def test_normalizer_handles_kg_t_and_usd_per_t_once():
    assert convert_quantity(1, "t", "kg") == pytest.approx(1000)
    assert convert_quantity(125200, "kg", "t") == pytest.approx(125.2)
    assert convert_quantity(1020, "USD/t", "USD/kg") == pytest.approx(1.02)
    assert convert_quantity(1.02, "USD/kg", "USD/t") == pytest.approx(1020)
    trace = conversion_trace(1020, "USD/t", "USD/kg")
    assert trace["input_value"] == 1020
    assert trace["output_value"] == pytest.approx(1.02)


def test_normalizer_rejects_incompatible_units_and_requires_documented_fx():
    with pytest.raises(ValueError, match="incompatible"):
        convert_quantity(1, "kg", "USD/kg")
    with pytest.raises(ValueError, match="tipo de cambio"):
        convert_quantity(1, "ARS/kg", "USD/kg")
    fx = {"rate": 0.001, "date": "2026-12-13", "source": "Fuente de prueba", "from_currency": "ARS", "to_currency": "USD"}
    assert convert_quantity(1000, "ARS/kg", "USD/kg", fx=fx) == pytest.approx(1)


def test_normalizer_requires_context_for_jornadas_and_converts_monthly_rates():
    with pytest.raises(ValueError, match="explícito"):
        convert_quantity(1, "jornada", "h")
    assert convert_quantity(2, "jornada", "h", context={"hours_per_day": 8}) == pytest.approx(16)
    assert convert_quantity(2, "USD/month", "USD/year") == pytest.approx(24)


def test_contract_rejects_period_mismatch_and_unverifiable_validated_records():
    with pytest.raises(ValueError, match="requiere período"):
        validate_economic_record(_record(unit="USD/month", period="year"))
    report = audit_economic_records([_record(status="validated")], "USD")
    assert report["critical_alert_count"] == 1
    assert report["alerts"][0]["code"] == "validated_without_evidence"
    with pytest.raises(ValueError, match="difiere"):
        validate_economic_record(_record(currency="ARS"), project_currency="USD")


def test_audit_reports_possible_duplicate_without_removing_costs():
    records = [
        _record(id="cost:crew", name="Cuadrilla", includes=["personal recolección"]),
        _record(id="cost:harvest", name="Servicio de cosecha", includes=["personal recolección"]),
    ]
    report = audit_economic_records(records, "USD")
    assert report["record_count"] == 2
    assert any(item["code"] == "possible_overlap" for item in report["alerts"])


def test_registry_is_derived_and_does_not_migrate_or_write_existing_values(tmp_path):
    path = tmp_path / "economic-state.json"
    store = AgroYieldStore(path)
    before = json.loads(path.read_text(encoding="utf-8"))
    first = store.state()
    second = store.state()
    after = json.loads(path.read_text(encoding="utf-8"))

    assert before == after
    assert first["economic_registry"][0]["schema_version"] == 0
    assert [row["id"] for row in first["economic_registry"][0]["records"]] == [
        row["id"] for row in second["economic_registry"][0]["records"]
    ]
    profile_prices = [row for row in first["economic_registry"][0]["records"] if row["category"] == "commercial_price"]
    assert profile_prices
    assert all(row["calculation_unit"] == "USD/kg" for row in profile_prices)
    assert all(row["status"] == "estimated" for row in profile_prices)


def test_explicit_cost_edit_has_backup_history_and_reversible_migration(tmp_path):
    path = tmp_path / "economic-edit.json"
    store = AgroYieldStore(path)
    before = store.state()
    project_id = before["projects"][0]["id"]
    base = next(row for row in before["scenarios"] if row["project_id"] == project_id)
    original_parameters = copy.deepcopy(base["parameters"])
    record = next(
        row for row in before["economic_registry"][0]["records"]
        if row["id"] == f"simple:{base['id']}:parameter:personnel_cost_ars_year"
    )
    edited = copy.deepcopy(record)
    edited["value"] = record["value"] + 17
    edited.update({"source": "Costeo cargado por operador", "reference_date": "2026-12-13", "status": "estimated"})

    result = store.update_economic_record(project_id, record["id"], edited, "Actualizar fuente y costo anual")
    history_id = result["registry"]["history"][-1]["id"]
    history = result["registry"]["history"][-1]
    assert history["before"]["value"] == record["value"]
    assert history["after"]["value"] == record["value"] + 17
    assert history["backup"]
    assert path.with_name(history["backup"]).is_file()
    assert result["registry"]["schema_version"] == 1
    assert result["record"]["value"] == record["value"] + 17

    restored = store.revert_economic_record(project_id, history_id)
    assert restored["record"]["value"] == record["value"]
    state = store.state()
    restored_scenario = next(row for row in state["scenarios"] if row["id"] == base["id"])
    assert restored_scenario["parameters"] == original_parameters
    assert state["economic_registry"][0]["history"][-1]["action"] == "reverted"


def test_reversion_refuses_to_overwrite_a_later_scenario_edit(tmp_path):
    store = AgroYieldStore(tmp_path / "economic-conflict.json")
    state = store.state()
    project_id = state["projects"][0]["id"]
    scenario = next(row for row in state["scenarios"] if row["project_id"] == project_id)
    record = next(
        row for row in state["economic_registry"][0]["records"]
        if row["id"] == f"simple:{scenario['id']}:parameter:personnel_cost_ars_year"
    )
    edited = copy.deepcopy(record)
    edited["value"] = record["value"] + 5
    edited.update({"source": "Fuente", "reference_date": "2026-12-13", "status": "estimated"})
    result = store.update_economic_record(project_id, record["id"], edited, "Primer cambio")
    history_id = result["registry"]["history"][-1]["id"]

    parameters = copy.deepcopy(scenario["parameters"])
    parameters["personnel_cost_ars_year"] += 1
    store.update_scenario(scenario["id"], scenario["name"], parameters, scenario.get("commercial_profile"))
    with pytest.raises(ValueError, match="cambió después"):
        store.revert_economic_record(project_id, history_id)


def test_commercial_edit_normalizes_once_and_revert_restores_legacy_source(tmp_path):
    path = tmp_path / "economic-price.json"
    store = AgroYieldStore(path)
    state = store.state()
    project_id = state["projects"][0]["id"]
    scenario = next(row for row in state["scenarios"] if row["project_id"] == project_id)
    original_parameters = copy.deepcopy(scenario["parameters"])
    flour = next(
        row for row in state["economic_registry"][0]["records"]
        if row["binding"].get("kind") == "commercial_line" and row["binding"].get("product_key") == "flour"
    )
    edited = copy.deepcopy(flour)
    edited.update({"value": 1020, "unit": "USD/t", "currency": "USD", "status": "estimated", "commercial_status": "estimate"})
    result = store.update_economic_record(project_id, flour["id"], edited, "Fijar unidad de precio explícitamente")

    assert result["record"]["value"] == 1020
    assert result["record"]["unit"] == "USD/t"
    assert result["record"]["calculation_value"] == pytest.approx(1.02)
    assert result["record"]["calculation_unit"] == "USD/kg"
    scenario_after = next(row for row in store.state()["scenarios"] if row["id"] == scenario["id"])
    assert scenario_after["commercial_profile"]["lines"][0]["price_conversion"]["output_value"] > 0
    assert scenario_after["parameters"] == original_parameters

    history_id = result["registry"]["history"][-1]["id"]
    reverted = store.revert_economic_record(project_id, history_id)
    assert reverted["record"]["value"] == flour["value"]
    raw_scenario = next(row for row in json.loads(path.read_text())["scenarios"] if row["id"] == scenario["id"])
    assert "commercial_profile" not in raw_scenario


def test_legacy_price_migration_requires_units_and_is_reversible(tmp_path):
    path = tmp_path / "legacy-price-migration.json"
    store = AgroYieldStore(path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    scenario = raw["scenarios"][0]
    scenario["parameters"].pop("flour_price_unit", None)
    scenario["parameters"]["flour_price"] = 999
    path.write_text(json.dumps(raw), encoding="utf-8")
    store = AgroYieldStore(path)
    project_id = scenario["project_id"]

    preview = store.preview_legacy_price_migration(project_id)
    ambiguous = next(row for row in preview["rows"] if row["scenario_id"] == scenario["id"] and row["product_key"] == "flour")
    assert ambiguous["needs_explicit_unit"] is True
    with pytest.raises(ValueError, match="sin unidad"):
        store.apply_legacy_price_migration(project_id, {}, "No adivinar unidad")

    units = {scenario["id"]: {"flour": "t"}}
    preview = store.preview_legacy_price_migration(project_id, units)
    assert next(row for row in preview["rows"] if row["scenario_id"] == scenario["id"] and row["product_key"] == "flour")["status"] == "divergent"
    result = store.apply_legacy_price_migration(project_id, units, "Unidad confirmada desde documento fuente")
    migrated_scenario = next(row for row in store.state()["scenarios"] if row["id"] == scenario["id"])
    line = next(row for row in migrated_scenario["commercial_profile"]["lines"] if row["product_key"] == "flour")
    assert (line["price_value"], line["price_unit"], line["status"]) == (999, "t", "estimate")
    migration_id = result["migration"]["id"]
    assert result["migration"]["backup"]
    assert path.with_name(result["migration"]["backup"]).is_file()

    store.revert_legacy_price_migration(project_id, migration_id)
    restored_raw = json.loads(path.read_text(encoding="utf-8"))
    restored_scenario = next(row for row in restored_raw["scenarios"] if row["id"] == scenario["id"])
    assert "commercial_profile" not in restored_scenario
    assert restored_scenario["parameters"]["flour_price"] == 999
    assert "flour_price_unit" not in restored_scenario["parameters"]


def test_commercial_quote_in_foreign_currency_requires_and_uses_documented_fx(tmp_path):
    store = AgroYieldStore(tmp_path / "economic-fx.json")
    state = store.state()
    project_id = state["projects"][0]["id"]
    line = next(
        row for row in state["economic_registry"][0]["records"]
        if row["binding"].get("kind") == "commercial_line"
    )
    edited = copy.deepcopy(line)
    denominator = line["unit"].split("/")[-1]
    edited.update({
        "unit": f"EUR/{denominator}", "currency": "EUR", "fx_to_project": 1.25,
        "fx_date": "2026-12-13", "fx_source": "FX documentado de prueba",
    })
    result = store.update_economic_record(project_id, line["id"], edited, "Registrar divisa y FX de prueba")

    assert result["record"]["value"] == line["value"]
    assert result["record"]["unit"] == f"EUR/{denominator}"
    assert result["record"]["calculation_unit"] == "USD/kg"
    assert result["record"]["calculation_value"] == pytest.approx(line["calculation_value"] * 1.25)


def test_economic_registry_and_update_http_routes(tmp_path):
    store = AgroYieldStore(tmp_path / "economic-http.json")
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(f"{base_url}/api/state") as response:
            state = json.loads(response.read())
        project_id = state["projects"][0]["id"]
        registry = next(row for row in state["economic_registry"] if row["project_id"] == project_id)
        record = next(row for row in registry["records"] if row["id"].endswith(":personnel_cost_ars_year"))
        edited = copy.deepcopy(record)
        edited["value"] += 3
        edited.update({"source": "Fuente HTTP de prueba", "reference_date": "2026-12-13", "status": "estimated"})
        request = Request(
            f"{base_url}/api/economic-records/update",
            data=json.dumps({"project_id": project_id, "record_id": record["id"], "record": edited, "reason": "Prueba HTTP"}).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urlopen(request) as response:
            result = json.loads(response.read())
        assert result["record"]["value"] == record["value"] + 3
        assert result["registry"]["history"][-1]["reason"] == "Prueba HTTP"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)