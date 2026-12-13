"""Local HTTP API and static UI for the standalone AgroYield simulator."""

from __future__ import annotations

import csv
import io
import json
import mimetypes
import re
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .commercial import default_commercial_profile, simulate_commercial
from .engine import FIELD_SCHEMA, sensitivity, simulate
from .store import AgroYieldStore
from .tokenization import (
    build_unsigned_mint,
    cip26_mapping,
    inspect_transaction_confirmation,
    merge_wallet_witnesses,
    preprod_context,
    signed_transaction_body_hash,
    submit_signed_tx,
    transaction_body_hash,
    validate_token_config,
)

_SCENARIO_ROUTE = re.compile(r"^/api/scenarios/([a-f0-9]{32})(?:/(duplicate|run|report\.csv))?$")
_PROJECT_ROUTE = re.compile(r"^/api/projects/([a-f0-9]{32})$")
_PLAN_ROUTE = re.compile(r"^/api/planning/([a-f0-9]{32})$")
_PLAN_REPORT_ROUTE = re.compile(r"^/api/planning/([a-f0-9]{32})/report\.json$")
_RUN_CSV_ROUTE = re.compile(r"^/api/runs/([a-f0-9]{32})\.csv$")
_TOKEN_METADATA_ROUTE = re.compile(r"^/api/tokenization/metadata/([a-f0-9]{32})/([a-f0-9]{32})\.json$")
_MAX_BODY_BYTES = 1_000_000


def _csv_report(
    scenario: dict[str, Any], project: dict[str, Any], commercial_profile: dict[str, Any] | None = None
) -> str:
    profile = commercial_profile or scenario.get("commercial_profile") or default_commercial_profile(
        scenario["parameters"], project["currency"]
    )
    result = simulate_commercial(scenario["parameters"], profile, project["currency"])
    production = result["production"]
    industrial = result["industrial"]
    commercial = result["commercial"]
    financial = result["financial"]
    parameters = scenario["parameters"]
    row = {
        "fecha_reporte_utc": scenario.get("updated_at", ""),
        "proyecto": project["name"],
        "escenario": scenario["name"],
        "moneda": project["currency"],
        "estado_calidad_economica": json.dumps(scenario.get("economic_quality", {}), ensure_ascii=False, separators=(",", ":")),
        "nota_modelo": "Supuestos demostrativos; no son mediciones verificadas ni cotizaciones reales",
        "superficie_ha": parameters["area_ha"],
        "arboles_estimados": production["estimated_trees"],
        "produccion_potencial_kg": production["potential_production_kg"],
        "materia_prima_recolectada_kg": production["collected_kg"],
        "materia_prima_procesable_kg": industrial["processable_raw_kg"],
        "harina_kg": industrial["flour_kg"],
        "semillas_kg": industrial["seeds_kg"],
        "subproductos_kg": industrial["byproducts_kg"],
        "residuos_kg": industrial["residues_kg"],
        f"ingresos_anuales_{project['currency']}_anio": commercial["total_revenue_ars"],
        f"costos_operativos_anuales_{project['currency']}_anio": financial["operating_costs_ars_year"],
        f"ebitda_anual_{project['currency']}_anio": financial["ebitda_ars_year"],
        f"inversion_total_{project['currency']}": financial["total_investment_ars"],
        f"financiacion_externa_{project['currency']}": financial["external_funding_need_ars"],
        f"punto_equilibrio_ingresos_{project['currency']}_anio": financial["break_even_revenue_ars_year"],
        f"van_{project['currency']}": financial["npv_ars"],
        "tir_pct": financial["irr_pct"] if financial["irr_pct"] is not None else "",
        "recuperacion_anios": financial["payback_years"] if financial["payback_years"] is not None else "",
        "cuellos_de_botella": "; ".join(industrial["bottlenecks"]),
        "trazabilidad_ingresos_json": json.dumps(commercial["revenue_breakdown"], ensure_ascii=False, separators=(",", ":")),
        "trazabilidad_canales_json": json.dumps(commercial["market_trace"], ensure_ascii=False, separators=(",", ":")),
        "historial_migraciones_precios_json": json.dumps(
            scenario.get("price_migration_history", []), ensure_ascii=False, separators=(",", ":")
        ),
        "disposicion_productos_json": json.dumps(commercial["products"], ensure_ascii=False, separators=(",", ":")),
        "costos_operativos_detalle_json": json.dumps(financial["cost_components_ars_year"], ensure_ascii=False, separators=(",", ":")),
        "trazabilidad_recoleccion_json": json.dumps(financial["collection_cost_trace"], ensure_ascii=False, separators=(",", ":")),
        "flujos_caja_van_json": json.dumps(financial["cash_flow_table"], ensure_ascii=False, separators=(",", ":")),
    }
    for product in commercial["revenue_breakdown"]:
        product_key = {"Harina": "harina", "Semillas": "semillas", "Subproductos": "subproductos"}[product["product"]]
        row.update(
            {
                f"{product_key}_producido_kg": product["produced_kg"],
                f"{product_key}_vendido_kg": product["sold_kg"],
                f"precio_{product_key}_{project['currency']}_{product['price_unit']}": product["price_value"],
                f"ingreso_{product_key}_{project['currency']}_anio": product["revenue"],
            }
        )
    for product_key, summary in commercial["products"].items():
        row.update(
            {
                f"{product_key}_apto_comercializacion_kg": summary["saleable_kg"],
                f"{product_key}_vendido_kg": summary["sold_kg"],
                f"{product_key}_autoconsumo_kg": summary["autoconsumption_kg"],
                f"{product_key}_inventario_kg": summary["inventory_kg"],
                f"{product_key}_sin_asignar_kg": summary["unallocated_kg"],
                f"ingreso_{product_key}_{project['currency']}_anio": summary["revenue_project_currency"],
            }
        )
    for index, line in enumerate(commercial["market_trace"], start=1):
        key = f"canal_{index}"
        row.update(
            {
                f"{key}_producto": line["product_label"],
                f"{key}_calidad": line["quality_label"],
                f"{key}_destino": line["market_label"],
                f"{key}_cantidad_vendida_kg": line["sold_kg"],
                f"{key}_precio_original": line["price_value"],
                f"{key}_moneda_precio": line["currency"],
                f"{key}_unidad_precio": line["price_unit"],
                f"{key}_precio_equivalente_{line['currency']}_kg": line["price_per_kg_quote"],
                f"{key}_precio_equivalente_{line['currency']}_t": line["price_per_t_quote"],
                f"{key}_precio_usado_motor_{project['currency']}_kg": line["price_project_per_kg"],
                f"{key}_ingreso_{project['currency']}_anio": line["revenue_project_currency"],
                f"{key}_estado": line["status"],
                f"{key}_fuente": line["source"],
                f"{key}_url": line["source_url"],
                f"{key}_fecha": line["quote_date"],
            }
        )
    row.update({f"costo_{key}_{project['currency']}_anio": value for key, value in financial["cost_components_ars_year"].items()})
    row.update({f"param_{key}": value for key, value in parameters.items()})
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=row.keys())
    writer.writeheader()
    writer.writerow(row)
    return output.getvalue()


def make_handler(store: AgroYieldStore, web_dir: Path | None = None) -> type[BaseHTTPRequestHandler]:
    assets = web_dir or Path(__file__).with_name("web")

    class AgroYieldHandler(BaseHTTPRequestHandler):
        server_version = "AgroYield/1.0"

        def _headers(self, content_type: str, length: int, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self';",
            )
            self.end_headers()

        def _json(self, data: Any, status: int = 200) -> None:
            body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self._headers("application/json; charset=utf-8", len(body), status)
            self.wfile.write(body)

        def _error(self, error: Exception, status: int = 400) -> None:
            self._json({"error": str(error)}, status)

        def _read_json(self) -> dict[str, Any]:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError as error:
                raise ValueError("El tamaño del cuerpo no es válido.") from error
            if length <= 0 or length > _MAX_BODY_BYTES:
                raise ValueError("El cuerpo debe tener entre 1 byte y 1 MB.")
            try:
                body = json.loads(self.rfile.read(length))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise ValueError("El cuerpo debe ser JSON válido.") from error
            if not isinstance(body, dict):
                raise ValueError("El cuerpo JSON debe ser un objeto.")
            return body

        def _asset(self, name: str) -> None:
            allowed = {
                "index.html", "app.js", "styles.css", "planning.js", "planning.css", "price-analysis.css",
                "economics.css", "tokenization.js", "tokenization.css",
            }
            if name not in allowed:
                self._error(ValueError("No se encontró el recurso."), HTTPStatus.NOT_FOUND)
                return
            path = assets / name
            try:
                body = path.read_bytes()
            except OSError:
                self._error(ValueError("No se encontró el recurso."), HTTPStatus.NOT_FOUND)
                return
            content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self._headers(f"{content_type}; charset=utf-8", len(body))
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802 - standard library handler API
            request = urlsplit(self.path)
            if request.path == "/":
                self._asset("index.html")
                return
            if request.path.startswith("/static/"):
                self._asset(request.path.removeprefix("/static/"))
                return
            metadata_match = _TOKEN_METADATA_ROUTE.fullmatch(request.path)
            if metadata_match:
                project_id, prepare_id = metadata_match.groups()
                try:
                    issuance = store.token_preparation(project_id, prepare_id)
                    if issuance["status"] != "confirmed":
                        raise ValueError("El mapping CIP-26 solo está disponible después de confirmar el mint.")
                    tokenization = store.tokenization_state(project_id)
                    mapping = cip26_mapping(tokenization["config"], issuance["expected"]["asset_unit"])
                    body = json.dumps(mapping, ensure_ascii=False, indent=2).encode("utf-8")
                except (KeyError, ValueError) as error:
                    self._error(error, HTTPStatus.CONFLICT if "confirmar" in str(error) else HTTPStatus.NOT_FOUND)
                    return
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Content-Disposition", f'attachment; filename="{mapping["subject"]}.json"')
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)
                return
            if request.path == "/api/tokenization/status":
                env, context = preprod_context()
                latest = context.api.block_latest()
                tip = latest if isinstance(latest, dict) else vars(latest)
                self._json({
                    "network": env.network,
                    "provider": "Blockfrost/Demeter",
                    "connected": True,
                    "latest_height": tip.get("height"),
                    "latest_hash": tip.get("hash"),
                    "wallet_secrets_used": False,
                })
                return
            if request.path == "/api/state":
                data = store.state()
                data["field_schema"] = FIELD_SCHEMA
                self._json(data)
                return
            report_match = _PLAN_REPORT_ROUTE.fullmatch(request.path)
            if report_match:
                try:
                    report = store.planning_report(report_match.group(1))
                    body = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
                except KeyError as error:
                    self._error(error, HTTPStatus.NOT_FOUND)
                    return
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Content-Disposition", 'attachment; filename="agrofi-expediente-tecnico-economico.json"')
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)
                return
            if request.path == "/api/export.csv":
                scenario_id = parse_qs(request.query).get("scenario_id", [""])[0]
                try:
                    scenario, project = store.scenario_report(scenario_id)
                    body = _csv_report(scenario, project).encode("utf-8-sig")
                except (KeyError, ValueError) as error:
                    self._error(error, HTTPStatus.NOT_FOUND if isinstance(error, KeyError) else HTTPStatus.BAD_REQUEST)
                    return
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Content-Disposition", 'attachment; filename="agroyield-reporte.csv"')
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)
                return
            run_match = _RUN_CSV_ROUTE.fullmatch(request.path)
            if run_match:
                try:
                    run = store.saved_run(run_match.group(1))
                    scenario = {
                        "name": run["scenario_name"],
                        "parameters": run["parameters"],
                        "commercial_profile": run.get("commercial_profile"),
                        "updated_at": run["created_at"],
                    }
                    project = {"name": run["project_name"], "currency": run["currency"]}
                    body = _csv_report(scenario, project, run.get("commercial_profile")).encode("utf-8-sig")
                except KeyError as error:
                    self._error(error, HTTPStatus.NOT_FOUND)
                    return
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Content-Disposition", 'attachment; filename="agroyield-reporte.csv"')
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)
                return
            self._error(ValueError("No se encontró la ruta."), HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:  # noqa: N802 - standard library handler API
            try:
                body = self._read_json()
                if self.path == "/api/price-analysis":
                    result = store.price_analysis(
                        body.get("project_id"),
                        body.get("scenario_id"),
                        body.get("custom_cases", []),
                        body.get("target_rates", []),
                    )
                    self._json({"analysis": result})
                    return
                if self.path == "/api/economic-records/update":
                    result = store.update_economic_record(
                        body.get("project_id"), body.get("record_id"), body.get("record"), body.get("reason")
                    )
                    self._json(result)
                    return
                if self.path == "/api/economic-records/revert":
                    result = store.revert_economic_record(body.get("project_id"), body.get("history_id"))
                    self._json(result)
                    return
                if self.path == "/api/economic-records/legacy-prices":
                    action = body.get("action")
                    if action == "preview":
                        result = store.preview_legacy_price_migration(body.get("project_id"), body.get("units"))
                    elif action == "apply":
                        result = store.apply_legacy_price_migration(
                            body.get("project_id"), body.get("units", {}), body.get("reason")
                        )
                    elif action == "revert":
                        result = store.revert_legacy_price_migration(body.get("project_id"), body.get("migration_id"))
                    else:
                        raise ValueError("La acción debe ser preview, apply o revert.")
                    self._json(result)
                    return
                if self.path == "/api/price-unit-migration":
                    project_id = body.get("project_id")
                    action = body.get("action")
                    if action == "preview":
                        migration = store.preview_price_unit_correction(project_id)
                    elif action == "apply":
                        migration = store.apply_price_unit_correction(project_id)
                    elif action == "revert":
                        migration = store.revert_price_unit_correction(project_id)
                    else:
                        raise ValueError("La acción debe ser preview, apply o revert.")
                    self._json({"migration": migration})
                    return
                if self.path == "/api/scenarios/price-hypotheses":
                    result = store.create_unit_hypothesis_scenarios(body.get("project_id"))
                    self._json(result, HTTPStatus.CREATED)
                    return
                if self.path == "/api/scenarios/demo-hackathon":
                    scenario, created = store.create_demo_hackathon_scenario(body.get("project_id"))
                    self._json({"scenario": scenario, "created": created}, HTTPStatus.CREATED if created else HTTPStatus.OK)
                    return
                demo_cost_match = re.fullmatch(r"/api/scenarios/([a-f0-9]{32})/demo-costs", self.path)
                if demo_cost_match:
                    result = store.reset_demo_economic_inputs(demo_cost_match.group(1))
                    self._json(result)
                    return
                if self.path == "/api/tokenization/config":
                    project_id = body.get("project_id")
                    scenario_id = body.get("scenario_id")
                    config = validate_token_config(body.get("config"))
                    project = next((item for item in store.state()["projects"] if item["id"] == project_id), None)
                    if project is None:
                        raise ValueError("El proyecto seleccionado no existe.")
                    config["currency"] = project["currency"]
                    entry = store.save_tokenization_config(project_id, scenario_id, config)
                    self._json({"tokenization": entry})
                    return
                if self.path == "/api/tokenization/prepare":
                    project_id = body.get("project_id")
                    scenario_id = body.get("scenario_id")
                    state = store.state()
                    project = next((item for item in state["projects"] if item["id"] == project_id), None)
                    scenario = next((item for item in state["scenarios"] if item["id"] == scenario_id), None)
                    if project is None or scenario is None or scenario["project_id"] != project_id:
                        raise ValueError("Seleccioná un escenario válido del proyecto actual.")
                    config = validate_token_config(body.get("config"))
                    config["currency"] = project["currency"]
                    env, context = preprod_context()
                    prepared = build_unsigned_mint(
                        config=config,
                        wallet_address_hex=body.get("wallet_address"),
                        context=context,
                    )
                    prepare_id = uuid.uuid4().hex
                    linked = simulate_commercial(
                        scenario["parameters"], scenario["commercial_profile"], project["currency"]
                    )
                    prepared["linked_economics"] = {
                        "scenario_id": scenario_id,
                        "scenario_name": scenario["name"],
                        "revenue": linked["financial"]["total_revenue_ars_year"],
                        "opex": linked["financial"]["operating_costs_ars_year"],
                        "ebitda": linked["financial"]["ebitda_ars_year"],
                        "npv": linked["financial"]["npv_ars"],
                        "currency": project["currency"],
                        "status": "simulated project scenario; not an on-chain valuation",
                    }
                    prepared["network"] = env.network
                    store.register_token_preparation(
                        project_id, prepare_id, scenario_id, config, prepared
                    )
                    prepared["prepare_id"] = prepare_id
                    self._json({"prepared": prepared}, HTTPStatus.CREATED)
                    return
                if self.path == "/api/tokenization/signature":
                    project_id = body.get("project_id")
                    preparation = store.token_preparation(project_id, body.get("prepare_id"))
                    if preparation["status"] != "prepared":
                        raise ValueError("La preparación ya fue utilizada o no está lista para firmar.")
                    actual_hash = transaction_body_hash(body.get("unsigned_tx_cbor"))
                    if actual_hash != preparation["tx_body_hash"]:
                        raise ValueError("El cuerpo de la transacción cambió desde su preparación.")
                    signed_tx = merge_wallet_witnesses(
                        body.get("unsigned_tx_cbor"), body.get("wallet_witness_cbor")
                    )
                    self._json({"signed_tx_cbor": signed_tx})
                    return
                if self.path == "/api/tokenization/submit":
                    project_id = body.get("project_id")
                    prepare_id = body.get("prepare_id")
                    signed_tx_cbor = body.get("signed_tx_cbor")
                    preparation = store.token_preparation(project_id, prepare_id)
                    if preparation["status"] != "prepared":
                        raise ValueError("La preparación no está lista para enviarse.")
                    if signed_transaction_body_hash(signed_tx_cbor) != preparation["tx_body_hash"]:
                        raise ValueError("La transacción firmada no coincide con el cuerpo preparado.")
                    _, context = preprod_context()
                    tx_hash = submit_signed_tx(context, signed_tx_cbor)
                    issuance = store.mark_token_submitted(project_id, prepare_id, tx_hash)
                    self._json({"issuance": issuance}, HTTPStatus.ACCEPTED)
                    return
                if self.path == "/api/tokenization/confirm":
                    project_id = body.get("project_id")
                    prepare_id = body.get("prepare_id")
                    issuance = store.token_preparation(project_id, prepare_id)
                    if issuance["status"] not in {"submitted", "pending"} or not issuance["tx_hash"]:
                        raise ValueError("La transacción todavía no fue enviada por la wallet.")
                    _, context = preprod_context()
                    result = inspect_transaction_confirmation(
                        context, issuance["tx_hash"], issuance["expected"]
                    )
                    updated = store.record_token_confirmation(project_id, prepare_id, result)
                    self._json({"issuance": updated})
                    return
                if self.path == "/api/pricing-scenarios":
                    scenario = store.create_price_scenario(
                        body.get("source_scenario_id"), body.get("name"), body.get("prices")
                    )
                    self._json({"scenario": scenario}, HTTPStatus.CREATED)
                    return
                if self.path == "/api/simulate":
                    parameters = body.get("parameters")
                    profile = body.get("commercial_profile")
                    currency = body.get("currency", "USD")
                    if profile is None:
                        profile = default_commercial_profile(parameters, currency)
                    result = simulate_commercial(parameters, profile, currency)
                    sensitivity_rows = sensitivity(result["parameters"])
                    if body.get("project_id") and body.get("scenario_id"):
                        result["economic_quality"] = store.scenario_economic_quality(
                            body["project_id"], body["scenario_id"]
                        )
                    self._json({"result": result, "sensitivity": sensitivity_rows})
                    return
                if self.path == "/api/projects":
                    self._json({"project": store.add_project(body)}, HTTPStatus.CREATED)
                    return
                if self.path == "/api/scenarios":
                    scenario = store.create_scenario(
                        body.get("project_id"), body.get("name"), body.get("parameters"),
                        body.get("commercial_profile"),
                    )
                    self._json({"scenario": scenario}, HTTPStatus.CREATED)
                    return
                match = _SCENARIO_ROUTE.fullmatch(urlsplit(self.path).path)
                if not match:
                    self._error(ValueError("No se encontró la ruta."), HTTPStatus.NOT_FOUND)
                    return
                scenario_id, action = match.groups()
                if action == "duplicate":
                    self._json({"scenario": store.duplicate_scenario(scenario_id)}, HTTPStatus.CREATED)
                elif action == "run":
                    self._json({"run": store.run_scenario(scenario_id)}, HTTPStatus.CREATED)
                else:
                    self._error(ValueError("Acción no permitida."), HTTPStatus.METHOD_NOT_ALLOWED)
            except KeyError as error:
                self._error(error, HTTPStatus.NOT_FOUND)
            except (ValueError, TypeError) as error:
                self._error(error)
            except (OSError, json.JSONDecodeError) as error:
                self._error(ValueError(f"No se pudieron guardar los datos: {error}"), HTTPStatus.INTERNAL_SERVER_ERROR)

        def do_PUT(self) -> None:  # noqa: N802 - standard library handler API
            try:
                body = self._read_json()
                plan_match = _PLAN_ROUTE.fullmatch(urlsplit(self.path).path)
                if plan_match:
                    plan = store.update_plan(plan_match.group(1), body)
                    self._json({"plan": plan})
                    return
                project_match = _PROJECT_ROUTE.fullmatch(urlsplit(self.path).path)
                if project_match:
                    project = store.update_project(project_match.group(1), body)
                    self._json({"project": project})
                    return
                scenario_match = _SCENARIO_ROUTE.fullmatch(urlsplit(self.path).path)
                if scenario_match and scenario_match.group(2) is None:
                    scenario = store.update_scenario(
                        scenario_match.group(1), body.get("name"), body.get("parameters"),
                        body.get("commercial_profile"),
                    )
                    self._json({"scenario": scenario})
                    return
                self._error(ValueError("No se encontró la ruta."), HTTPStatus.NOT_FOUND)
            except KeyError as error:
                self._error(error, HTTPStatus.NOT_FOUND)
            except (ValueError, TypeError) as error:
                self._error(error)
            except OSError as error:
                self._error(ValueError(f"No se pudieron guardar los datos: {error}"), HTTPStatus.INTERNAL_SERVER_ERROR)

        def do_DELETE(self) -> None:  # noqa: N802 - standard library handler API
            path = urlsplit(self.path).path
            project_match = _PROJECT_ROUTE.fullmatch(path)
            if project_match:
                try:
                    store.delete_project(project_match.group(1))
                    self._json({"ok": True})
                except KeyError as error:
                    self._error(error, HTTPStatus.NOT_FOUND)
                except OSError as error:
                    self._error(ValueError(f"No se pudieron guardar los datos: {error}"), HTTPStatus.INTERNAL_SERVER_ERROR)
                return

            match = _SCENARIO_ROUTE.fullmatch(path)
            if not match or match.group(2) is not None:
                self._error(ValueError("No se encontró la ruta."), HTTPStatus.NOT_FOUND)
                return
            try:
                store.delete_scenario(match.group(1))
                self._json({"ok": True})
            except KeyError as error:
                self._error(error, HTTPStatus.NOT_FOUND)
            except ValueError as error:
                self._error(error)
            except OSError as error:
                self._error(ValueError(f"No se pudieron guardar los datos: {error}"), HTTPStatus.INTERNAL_SERVER_ERROR)

        def log_message(self, format: str, *args: Any) -> None:
            # Keep the local demo quiet; never log request bodies or parameter values.
            return

    return AgroYieldHandler


def serve(host: str = "127.0.0.1", port: int = 8765, store: AgroYieldStore | None = None) -> None:
    repository = store or AgroYieldStore()
    httpd = ThreadingHTTPServer((host, port), make_handler(repository))
    httpd.daemon_threads = True
    print(f"AgroYield Simulator disponible en http://{host}:{port} (Ctrl+C para detener)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nAgroYield Simulator detenido.")
    finally:
        httpd.server_close()