import copy
import csv
import io
import json
import threading
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen

import pytest

from agroyield.commercial import default_commercial_profile, simulate_commercial, validate_commercial_profile
from agroyield.engine import default_scenarios
from agroyield.pricing import (
    make_price_profile,
    make_unit_hypothesis_profile,
    price_thresholds,
    run_price_analysis,
)
from agroyield.server import make_handler
from agroyield.store import AgroYieldStore


def _scenario_set(currency="USD"):
    scenarios = []
    for template in default_scenarios(200):
        scenario = copy.deepcopy(template)
        scenario.update(
            {
                "id": template["name"].lower(),
                "project_id": "project",
                "commercial_profile": default_commercial_profile(template["parameters"], currency),
            }
        )
        scenarios.append(scenario)
    return scenarios


def test_tonne_hypothesis_and_per_kg_equivalent_have_identical_revenue():
    scenario = _scenario_set()[0]
    per_tonne = make_unit_hypothesis_profile(scenario["commercial_profile"], "USD", "t")
    per_kg = make_unit_hypothesis_profile(scenario["commercial_profile"], "USD", "kg")

    assert [line["price_value"] for line in per_tonne["lines"]] == [1020, 500, 120]
    assert [line["price_unit"] for line in per_tonne["lines"]] == ["t"] * 3
    assert [line["price_value"] for line in per_kg["lines"]] == pytest.approx([1.02, 0.5, 0.12])
    assert [line["price_unit"] for line in per_kg["lines"]] == ["kg"] * 3

    result_t = simulate_commercial(scenario["parameters"], per_tonne, "USD")
    result_kg = simulate_commercial(scenario["parameters"], per_kg, "USD")
    assert result_t["commercial"]["total_revenue_ars"] == pytest.approx(
        result_kg["commercial"]["total_revenue_ars"]
    )
    for key in ("flour", "seeds", "byproducts"):
        assert result_t["commercial"]["products"][key]["revenue_project_currency"] == pytest.approx(
            result_kg["commercial"]["products"][key]["revenue_project_currency"]
        )
        assert result_t["commercial"]["products"][key]["sold_kg"] == pytest.approx(
            result_kg["commercial"]["products"][key]["sold_kg"]
        )
    assert result_t["industrial"] == result_kg["industrial"]
    for key in (
        "total_revenue_ars_year",
        "operating_costs_ars_year",
        "ebitda_ars_year",
        "break_even_revenue_ars_year",
        "total_investment_ars",
        "npv_ars",
        "payback_years",
    ):
        assert result_t["financial"][key] == pytest.approx(result_kg["financial"][key])
    assert result_t["financial"]["irr_pct"] == pytest.approx(result_kg["financial"]["irr_pct"])
    assert result_t["financial"]["cash_flow_table"] == result_kg["financial"]["cash_flow_table"]
    assert sum(row["present_value"] for row in result_t["financial"]["cash_flow_table"]) == pytest.approx(
        result_t["financial"]["npv_ars"]
    )
    if result_t["financial"]["ebitda_ars_year"] > 0:
        assert result_t["financial"]["payback_years"] == pytest.approx(
            result_t["financial"]["total_investment_ars"] / result_t["financial"]["ebitda_ars_year"]
        )
        irr_rate = result_t["financial"]["irr_pct"] / 100
        assert sum(
            row["net_cash_flow"] / ((1 + irr_rate) ** row["year"])
            for row in result_t["financial"]["cash_flow_table"]
        ) == pytest.approx(0, abs=0.01)
    else:
        assert result_t["financial"]["payback_years"] is None
        assert result_t["financial"]["irr_pct"] is None
    assert all(line["status"] == "estimate" for line in per_tonne["lines"])
    assert all("no es una cotización" in line["source"].lower() for line in per_tonne["lines"])


def test_commercial_profile_exposes_explicit_normalized_price_used_by_engine():
    scenario = _scenario_set()[1]
    profile = make_price_profile(
        scenario["commercial_profile"],
        {
            "flour": {"value": 1020, "unit": "t"},
            "seeds": {"value": 500, "unit": "t"},
            "byproducts": {"value": 120, "unit": "t"},
        },
        "USD",
    )
    validated = validate_commercial_profile(profile, "USD")

    assert [line["price_value"] for line in validated["lines"]] == [1020, 500, 120]
    assert [line["price_unit"] for line in validated["lines"]] == ["t"] * 3
    assert [line["price_per_kg_normalized"] for line in validated["lines"]] == pytest.approx(
        [1.02, 0.5, 0.12]
    )

    result = simulate_commercial(scenario["parameters"], validated, "USD")
    assert [line["price_per_kg_quote"] for line in result["commercial"]["market_trace"]] == pytest.approx(
        [1.02, 0.5, 0.12]
    )
    assert [line["price_per_kg_normalized"] for line in result["commercial"]["market_trace"]] == pytest.approx(
        [1.02, 0.5, 0.12]
    )


def _set_prices(scenario, values, units=None):
    units = units or {key: "kg" for key in values}
    for product_key, line in zip(
        ("flour", "seeds", "byproducts"), scenario["commercial_profile"]["lines"]
    ):
        line["price_value"] = values[product_key]
        line["price_unit"] = units[product_key]
        scenario["parameters"][{
            "flour": "flour_price",
            "seeds": "seed_price",
            "byproducts": "byproduct_price",
        }[product_key]] = values[product_key]
        scenario["parameters"][{
            "flour": "flour_price_unit",
            "seeds": "seed_price_unit",
            "byproducts": "byproduct_price_unit",
        }[product_key]] = units[product_key]


def test_price_unit_correction_is_explicit_scoped_audited_and_reversible(tmp_path):
    store = AgroYieldStore(tmp_path / "state.json")
    project_id = store._data["projects"][0]["id"]
    scenario = store._data["scenarios"][0]
    project = store._project(project_id)
    scenario["commercial_profile"] = default_commercial_profile(scenario["parameters"], "USD")
    _set_prices(scenario, {"flour": 1020, "seeds": 500, "byproducts": 120})
    store.update_scenario(
        scenario["id"], scenario["name"], scenario["parameters"], scenario["commercial_profile"]
    )
    before_scenario = copy.deepcopy(store._scenario(scenario["id"]))
    before_result = simulate_commercial(
        before_scenario["parameters"], before_scenario["commercial_profile"], "USD"
    )
    historical_run = store.run_scenario(scenario["id"])
    saved_run_before = copy.deepcopy(store.saved_run(historical_run["id"]))

    migration = store.apply_price_unit_correction(project_id)

    assert migration["status"] == "applied"
    assert migration["changed_lines"] == 3
    assert migration["changed_parameters"] == 3
    corrected = store.state()["scenarios"][0]
    assert [line["price_value"] for line in corrected["commercial_profile"]["lines"]] == [1020, 500, 120]
    assert [line["price_unit"] for line in corrected["commercial_profile"]["lines"]] == ["t"] * 3
    assert [line["price_per_kg_normalized"] for line in corrected["commercial_profile"]["lines"]] == pytest.approx(
        [1.02, 0.5, 0.12]
    )
    assert [corrected["parameters"][key] for key in ("flour_price_unit", "seed_price_unit", "byproduct_price_unit")] == ["t"] * 3
    assert store.saved_run(historical_run["id"]) == saved_run_before
    migration_run = store.run_scenario(scenario["id"])
    assert migration_run["price_migration_history"][-1]["status"] == "applied"
    assert all(change["before"]["unit"] == "kg" for change in migration["changes"])
    assert all(change["after"]["unit"] == "t" for change in migration["changes"])
    before_sources = {line["id"]: (line["source"], line["status"]) for line in before_scenario["commercial_profile"]["lines"]}
    assert all(
        (line["source"], line["status"]) == before_sources[line["id"]]
        for line in corrected["commercial_profile"]["lines"]
    )
    corrected_result = simulate_commercial(
        corrected["parameters"], corrected["commercial_profile"], "USD"
    )
    assert corrected_result["commercial"]["total_revenue_ars"] < before_result["commercial"]["total_revenue_ars"]
    assert corrected_result["financial"]["ebitda_ars_year"] != before_result["financial"]["ebitda_ars_year"]
    assert corrected_result["financial"]["npv_ars"] != before_result["financial"]["npv_ars"]
    assert corrected_result["financial"]["irr_pct"] != before_result["financial"]["irr_pct"]
    analysis = store.price_analysis(project_id, scenario["id"], [], [])
    corrected_original = next(
        row for row in analysis["comparison"]
        if row["scenario_id"] == scenario["id"] and row["kind"] == "original"
    )
    assert corrected_original["revenue_total"] == pytest.approx(
        corrected_result["commercial"]["total_revenue_ars"]
    )
    assert [line["price_per_kg_normalized"] for line in corrected_original["price_trace"]] == pytest.approx(
        [1.02, 0.5, 0.12]
    )

    restored = store.revert_price_unit_correction(project_id)
    assert restored["status"] == "reverted"
    scenario_after_rollback = store._scenario(scenario["id"])
    assert [line["price_value"] for line in scenario_after_rollback["commercial_profile"]["lines"]] == [
        line["price_value"] for line in before_scenario["commercial_profile"]["lines"]
    ]
    assert [line["price_unit"] for line in scenario_after_rollback["commercial_profile"]["lines"]] == ["kg"] * 3
    assert [scenario_after_rollback["parameters"][key] for key in ("flour_price_unit", "seed_price_unit", "byproduct_price_unit")] == ["kg"] * 3
    assert store._data["price_migrations"][-1]["status"] == "reverted"
    restored_result = simulate_commercial(
        scenario_after_rollback["parameters"], scenario_after_rollback["commercial_profile"], "USD"
    )
    assert restored_result["commercial"]["total_revenue_ars"] == pytest.approx(
        before_result["commercial"]["total_revenue_ars"]
    )
    assert restored_result["financial"]["npv_ars"] == pytest.approx(before_result["financial"]["npv_ars"])


def test_price_unit_correction_only_changes_exact_usd_kg_candidates(tmp_path):
    store = AgroYieldStore(tmp_path / "state.json")
    project_id = store._data["projects"][0]["id"]
    scenario = store._data["scenarios"][0]
    scenario["commercial_profile"] = default_commercial_profile(scenario["parameters"], "USD")
    _set_prices(scenario, {"flour": 1200, "seeds": 500, "byproducts": 120})
    store.update_scenario(
        scenario["id"], scenario["name"], scenario["parameters"], scenario["commercial_profile"]
    )

    migration = store.apply_price_unit_correction(project_id)
    corrected = store.state()["scenarios"][0]

    assert migration["changed_lines"] == 2
    assert migration["changed_parameters"] == 2
    assert corrected["commercial_profile"]["lines"][0]["price_value"] == 1200
    assert corrected["commercial_profile"]["lines"][0]["price_unit"] == "kg"
    assert [line["price_unit"] for line in corrected["commercial_profile"]["lines"][1:]] == ["t", "t"]


def test_price_unit_migration_refuses_to_rollback_over_later_edits(tmp_path):
    store = AgroYieldStore(tmp_path / "state.json")
    project_id = store._data["projects"][0]["id"]
    scenario = store._data["scenarios"][0]
    scenario["commercial_profile"] = default_commercial_profile(scenario["parameters"], "USD")
    _set_prices(scenario, {"flour": 1020, "seeds": 500, "byproducts": 120})
    store.update_scenario(
        scenario["id"], scenario["name"], scenario["parameters"], scenario["commercial_profile"]
    )
    store.apply_price_unit_correction(project_id)
    edited = store._scenario(scenario["id"])["commercial_profile"]
    edited["lines"][0]["price_value"] = 2.5
    store.update_scenario(scenario["id"], scenario["name"], scenario["parameters"], edited)
    before_revert = copy.deepcopy(store._scenario(scenario["id"]))

    with pytest.raises(ValueError, match="cambió después de la migración"):
        store.revert_price_unit_correction(project_id)

    assert store._scenario(scenario["id"]) == before_revert
    assert store._data["price_migrations"][-1]["status"] == "applied"


def test_original_profile_and_price_analysis_row_match_without_mutating_scenario():
    scenario = _scenario_set()[1]
    scenario["commercial_profile"] = make_price_profile(
        scenario["commercial_profile"],
        {
            "flour": {"value": 1020, "unit": "t"},
            "seeds": {"value": 0.5, "unit": "kg"},
            "byproducts": {"value": 120, "unit": "t"},
        },
        "USD",
    )
    original = copy.deepcopy(scenario)
    expected = simulate_commercial(scenario["parameters"], scenario["commercial_profile"], "USD")

    analysis = run_price_analysis([scenario], scenario["id"], "USD")
    original_row = next(row for row in analysis["comparison"] if row["kind"] == "original")
    equivalent_rows = [row for row in analysis["comparison"] if row["kind"].startswith("hypothesis_")]

    assert scenario == original
    assert original_row["revenue_total"] == pytest.approx(expected["commercial"]["total_revenue_ars"])
    assert original_row["ebitda"] == pytest.approx(expected["financial"]["ebitda_ars_year"])
    assert original_row["npv"] == pytest.approx(expected["financial"]["npv_ars"])
    assert original_row["cash_flow_table"] == expected["financial"]["cash_flow_table"]
    assert len(equivalent_rows) == 2
    for row in equivalent_rows:
        assert row["revenue_total"] == pytest.approx(original_row["revenue_total"])
        assert row["operating_costs"] == pytest.approx(original_row["operating_costs"])
        assert row["ebitda"] == pytest.approx(original_row["ebitda"])
        assert row["npv"] == pytest.approx(original_row["npv"])
        if original_row["irr_pct"] is None:
            assert row["irr_pct"] is None
        else:
            assert row["irr_pct"] == pytest.approx(original_row["irr_pct"])
        if original_row["payback_years"] is None:
            assert row["payback_years"] is None
        else:
            assert row["payback_years"] == pytest.approx(original_row["payback_years"])
        assert row["cash_flow_table"] == original_row["cash_flow_table"]


def test_price_analysis_break_even_uses_fixed_volumes_and_preserves_scale_metric():
    scenario = _scenario_set()[1]
    result = simulate_commercial(scenario["parameters"], scenario["commercial_profile"], "USD")
    expected_break_even = (
        result["financial"]["fixed_operating_costs_ars_year"]
        + result["financial"]["harvest_cost_ars_year"]
    ) / (1 - scenario["parameters"]["commercial_cost_pct"] / 100)
    rows = run_price_analysis([scenario], scenario["id"], "USD")["comparison"]

    assert all(row["break_even_revenue"] == pytest.approx(expected_break_even) for row in rows)
    original = next(row for row in rows if row["kind"] == "original")
    assert original["scale_break_even_revenue"] == pytest.approx(
        result["financial"]["break_even_revenue_ars_year"]
    )
    assert rows[1]["break_even_revenue"] == pytest.approx(rows[2]["break_even_revenue"])
    assert rows[1]["break_even_revenue"] != rows[1]["scale_break_even_revenue"]


def test_price_comparison_exposes_auditable_inputs_costs_and_financial_conventions():
    scenario = _scenario_set()[1]
    row = run_price_analysis([scenario], scenario["id"], "USD")["comparison"][0]
    trace = row["calculation_trace"]

    assert trace["physical_inputs"]["area_ha"] == scenario["parameters"]["area_ha"]
    assert trace["physical_inputs"]["tree_density_per_ha"] == scenario["parameters"]["tree_density_per_ha"]
    assert trace["physical_results"]["products"]["flour"]["sold_kg"] == pytest.approx(row["price_trace"][0]["sold_kg"])
    assert trace["cost_components"]
    assert sum(trace["cost_components"].values()) == pytest.approx(row["operating_costs"])
    assert sum(line["revenue_project_currency"] for line in row["price_trace"]) == pytest.approx(row["revenue_total"])
    for product_key, product in trace["physical_results"]["products"].items():
        assert product["sold_kg"] <= product["produced_kg"] + 1e-8
        assert sum(line["sold_kg"] for line in row["price_trace"] if line["product_key"] == product_key) == pytest.approx(product["sold_kg"])
    assert trace["financial_inputs"]["evaluation_years"] == scenario["parameters"]["evaluation_years"]
    assert trace["financial_inputs"]["discount_rate_pct"] == scenario["parameters"]["discount_rate_pct"]
    assert "supuesto" in trace["parameter_data_status"].lower()


def test_price_analysis_is_read_only_for_saved_originals(tmp_path):
    path = tmp_path / "state.json"
    store = AgroYieldStore(path)
    before_bytes = path.read_bytes()
    before_scenarios = copy.deepcopy(store._data["scenarios"])
    project_id = store._data["projects"][0]["id"]
    scenario = next(item for item in before_scenarios if item["project_id"] == project_id)

    store.price_analysis(project_id, scenario["id"], [], [10, 20])

    assert path.read_bytes() == before_bytes
    assert store._data["scenarios"] == before_scenarios


def test_price_matrix_reconciles_product_revenue_and_tracks_original_sources():
    scenarios = _scenario_set()
    selected = scenarios[1]["id"]
    result = run_price_analysis(
        scenarios,
        selected,
        "USD",
        custom_cases=[
            {
                "name": "Precio alternativo",
                "prices": {
                    "flour": {"value": 1.5, "unit": "kg"},
                    "seeds": {"value": 600, "unit": "t"},
                    "byproducts": {"value": 0.2, "unit": "kg"},
                },
            }
        ],
    )

    assert len(result["comparison"]) == 10
    original_rows = [row for row in result["comparison"] if row["kind"] == "original"]
    assert len(original_rows) == 3
    assert all(
        row["revenue_total"] == pytest.approx(sum(row["revenue_by_product"].values()))
        for row in result["comparison"]
    )
    assert all(
        row["opex_per_processed_t"] == pytest.approx(row["opex_per_processed_kg"] * 1000)
        for row in result["comparison"]
    )
    assert all(row["cash_flow_table"] for row in result["comparison"])
    hypothesis_t = next(row for row in result["comparison"] if row["kind"] == "hypothesis_t")
    hypothesis_kg = next(row for row in result["comparison"] if row["kind"] == "hypothesis_kg")
    assert hypothesis_t["revenue_total"] == pytest.approx(hypothesis_kg["revenue_total"])
    assert all(line["status"] == "estimate" for line in hypothesis_t["price_trace"])


def test_threshold_prices_meet_financial_targets_on_same_assumptions():
    scenario = _scenario_set()[1]
    thresholds = price_thresholds([scenario], "USD", [10, 20])[0]["thresholds"]

    assert {item["target"] for item in thresholds} == {
        "EBITDA ≥ 0 / cubrir OPEX",
        "Recuperar inversión dentro del horizonte",
        "VAN ≥ 0 al descuento del proyecto",
        "TIR objetivo 10%",
        "TIR objetivo 20%",
    }
    for threshold in thresholds:
        if threshold["price_multiplier"] is None:
            continue
        profile = make_unit_hypothesis_profile(scenario["commercial_profile"], "USD", "t")
        for line in profile["lines"]:
            line["price_value"] *= threshold["price_multiplier"]
        result = simulate_commercial(scenario["parameters"], profile, "USD")
        financial = result["financial"]
        if threshold["target"] == "EBITDA ≥ 0 / cubrir OPEX":
            assert financial["ebitda_ars_year"] >= -0.01
        elif threshold["target"].startswith("Recuperar inversión"):
            assert financial["payback_years"] <= scenario["parameters"]["evaluation_years"] + 1e-8
        elif threshold["target"].startswith("VAN"):
            assert financial["npv_ars"] >= -0.01
        else:
            rate = threshold["target_rate_pct"] / 100
            npv_at_target = sum(
                row["net_cash_flow"] / ((1 + rate) ** row["year"])
                for row in financial["cash_flow_table"]
            )
            assert npv_at_target >= -0.01


def test_tir_and_payback_thresholds_are_unavailable_without_initial_investment():
    scenario = _scenario_set()[1]
    scenario["parameters"]["capex_ars"] = 0
    scenario["parameters"]["working_capital_ars"] = 0

    thresholds = price_thresholds([scenario], "USD", [10])[0]["thresholds"]
    unavailable = {
        item["target"]: item
        for item in thresholds
        if item["target"].startswith(("Recuperar inversión", "TIR objetivo"))
    }

    assert unavailable["Recuperar inversión dentro del horizonte"]["price_multiplier"] is None
    assert "inversión total debe ser positiva" in unavailable["Recuperar inversión dentro del horizonte"]["validation_status"]
    assert unavailable["TIR objetivo 10%"]["price_multiplier"] is None
    assert "inversión total debe ser positiva" in unavailable["TIR objetivo 10%"]["validation_status"]


def test_saved_unit_hypotheses_are_independent_and_idempotent(tmp_path):
    store = AgroYieldStore(tmp_path / "state.json")
    original_scenarios = copy.deepcopy(store._data["scenarios"])
    original_by_id = {item["id"]: item for item in original_scenarios}
    project_id = store._data["projects"][0]["id"]

    created = store.create_unit_hypothesis_scenarios(project_id)
    assert len(created["created"]) == 6
    assert len(store._data["scenarios"]) == len(original_scenarios) + 6
    for scenario_id, original in original_by_id.items():
        assert store._scenario(scenario_id) == original

    for scenario in created["created"]:
        assert scenario["parameters"] == original_by_id[scenario["price_analysis"]["source_scenario_id"]]["parameters"]
        assert scenario["price_analysis"]["kind"] == "unit_hypothesis"
    store.create_unit_hypothesis_scenarios(project_id)
    assert len(store._data["scenarios"]) == len(original_scenarios) + 6


def test_price_analysis_http_and_static_stylesheet(tmp_path):
    store = AgroYieldStore(tmp_path / "state.json")
    original_scenarios = copy.deepcopy(store._data["scenarios"])
    project_id = store._data["projects"][0]["id"]
    source_id = next(item["id"] for item in original_scenarios if item["project_id"] == project_id)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"

    def post(path, payload):
        request = Request(
            f"{base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())

    try:
        with urlopen(f"{base_url}/static/price-analysis.css", timeout=5) as response:
            assert response.status == 200
            assert b"price-analysis-table" in response.read()

        persisted_before_preview = store.path.read_bytes()
        status, response = post(
            "/api/price-unit-migration", {"project_id": project_id, "action": "preview"}
        )
        assert status == 200
        preview = response["migration"]
        assert preview["changed_parameters"] == 1
        assert preview["changed_lines"] == 1
        assert any(
            entry["product_key"] == "flour" and entry["normalized_usd_per_kg"] == pytest.approx(1.02)
            for entry in preview["changes"]
        )
        assert store.path.read_bytes() == persisted_before_preview

        status, response = post(
            "/api/price-analysis",
            {"project_id": project_id, "scenario_id": source_id, "custom_cases": [], "target_rates": [10]},
        )
        assert status == 200
        assert len(response["analysis"]["comparison"]) == 9
        assert response["analysis"]["project_currency"] == "USD"

        status, response = post("/api/scenarios/price-hypotheses", {"project_id": project_id})
        assert status == 201
        assert len(response["created"]) == 6
        assert store._data["scenarios"][: len(original_scenarios)] == original_scenarios

        status, response = post(
            "/api/pricing-scenarios",
            {
                "source_scenario_id": source_id,
                "name": "Prueba configurable",
                "prices": {
                    "flour": {"value": 1.02, "unit": "kg"},
                    "seeds": {"value": 500, "unit": "t"},
                    "byproducts": {"value": 0.12, "unit": "kg"},
                },
            },
        )
        assert status == 201
        assert response["scenario"]["price_analysis"]["kind"] == "custom"
        assert response["scenario"]["parameters"] == store._scenario(source_id)["parameters"]

        status, response = post(
            "/api/price-unit-migration", {"project_id": project_id, "action": "apply"}
        )
        assert status == 200
        assert response["migration"]["status"] == "applied"
        assert store._scenario(source_id)["parameters"]["flour_price_unit"] == "t"
        with urlopen(f"{base_url}/api/export.csv?scenario_id={source_id}", timeout=5) as response:
            exported = response.read().decode("utf-8-sig")
        report_rows = list(csv.DictReader(io.StringIO(exported)))
        assert report_rows
        migration_history = json.loads(report_rows[0]["historial_migraciones_precios_json"])
        assert migration_history[-1]["status"] == "applied"
        assert "canal_1_precio_usado_motor_USD_kg" in report_rows[0]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)