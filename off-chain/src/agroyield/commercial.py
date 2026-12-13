"""Commercial price assumptions and channel-level revenue traceability."""

from __future__ import annotations

import copy
import math
import re
import uuid
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from .economic_contract import conversion_trace, convert_quantity
from .engine import validate_parameters, simulate

PRODUCTS = {
    "flour": {
        "label": "Harina",
        "output_key": "flour_kg",
        "price_key": "flour_price",
        "sales_key": "flour_sales_pct",
        "default_quality": "unspecified",
    },
    "seeds": {
        "label": "Semillas",
        "output_key": "seeds_kg",
        "price_key": "seed_price",
        "sales_key": "seed_sales_pct",
        "default_quality": "seeds",
    },
    "byproducts": {
        "label": "Subproductos",
        "output_key": "byproducts_kg",
        "price_key": "byproduct_price",
        "sales_key": "byproduct_sales_pct",
        "default_quality": "byproduct",
    },
}

MARKETS = {
    "unassigned": "Destino sin validar",
    "ar_wholesale": "Argentina · mayorista",
    "ar_retail": "Argentina · minorista",
    "industrial": "Mercado industrial",
    "international_wholesale": "Internacional · mayorista",
    "international_retail": "Internacional · minorista",
}

QUALITIES = {
    "unspecified": "Calidad/presentación sin especificar",
    "integral_flour": "Harina integral",
    "fine_flour": "Harina fina",
    "conventional_flour": "Harina convencional",
    "organic_pending": "Orgánica · certificación pendiente/no verificada",
    "organic_certified": "Orgánica certificada",
    "seeds": "Semillas",
    "industrial_fraction": "Fracción industrial",
    "byproduct": "Subproducto",
    "other": "Otro producto/fracción identificada",
}

STATUSES = {"estimate", "requested", "quoted", "verified"}
_TEXT_LIMITS = {
    "presentation": 160,
    "source": 180,
    "counterparty": 180,
    "country": 100,
    "quote_date": 10,
    "terms": 500,
    "source_url": 500,
    "certification_url": 500,
    "fx_date": 10,
    "fx_source": 180,
}


def _number(value: Any, label: str, *, minimum: float = 0, maximum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label}: ingresá un número finito.")
    number = float(value)
    if number < minimum or (maximum is not None and number > maximum):
        limit = f" entre {minimum:g} y {maximum:g}" if maximum is not None else f" mayor o igual a {minimum:g}"
        raise ValueError(f"{label}: el valor debe ser{limit}.")
    return number


def _clean_text(value: Any, label: str, limit: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label}: ingresá texto válido.")
    value = value.strip()
    if len(value) > limit:
        raise ValueError(f"{label}: máximo {limit} caracteres.")
    return value


def _validate_date(value: str, label: str, *, required: bool = False) -> str:
    if not value:
        if required:
            raise ValueError(f"{label}: este dato es obligatorio para validar la referencia.")
        return value
    try:
        date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{label}: usá el formato AAAA-MM-DD.") from error
    return value


def _validate_url(value: str, label: str, *, required: bool = False) -> str:
    if not value:
        if required:
            raise ValueError(f"{label}: agregá un enlace documental.")
        return value
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{label}: usá una URL http o https válida.")
    return value


def _normalized_price_per_kg(value: float, unit: str, currency: str) -> float:
    return convert_quantity(value, f"{currency}/{unit}", f"{currency}/kg")


def default_commercial_profile(parameters: dict[str, Any], currency: str) -> dict[str, Any]:
    """Build an ephemeral profile that exactly mirrors the legacy scenario inputs."""
    p = validate_parameters(parameters)
    lines = []
    for product_key, product in PRODUCTS.items():
        price_key = product["price_key"]
        lines.append(
            {
                "id": uuid.uuid4().hex,
                "product_key": product_key,
                "quality": product["default_quality"],
                "market": "unassigned",
                "include_in_projection": True,
                "allocation_pct": p[product["sales_key"]],
                "price_value": p[price_key],
                "price_unit": p[f"{price_key}_unit"],
                "currency": currency,
                "fx_to_project": 1,
                "presentation": "",
                "source": "",
                "counterparty": "",
                "quote_date": "",
                "country": "",
                "minimum_volume_kg": 0,
                "terms": "",
                "status": "estimate",
                "source_url": "",
                "certification_url": "",
                "fx_date": "",
                "fx_source": "",
            }
        )
    return {
        "version": 1,
        "dispositions": {
            key: {"saleable_pct": 100, "autoconsumption_pct": 0, "inventory_pct": 0}
            for key in PRODUCTS
        },
        "lines": lines,
    }


def validate_commercial_profile(profile: Any, project_currency: str) -> dict[str, Any]:
    if not isinstance(profile, dict) or profile.get("version") != 1:
        raise ValueError("El perfil comercial debe tener una versión compatible.")
    if not isinstance(project_currency, str) or not re.fullmatch(r"[A-Z]{3,5}", project_currency):
        raise ValueError("La moneda del proyecto no es válida.")
    lines = profile.get("lines")
    dispositions = profile.get("dispositions")
    if not isinstance(lines, list) or len(lines) > 100:
        raise ValueError("El perfil comercial admite hasta 100 líneas de venta.")
    if not isinstance(dispositions, dict):
        raise ValueError("Completá las disposiciones por producto.")

    clean_dispositions = {}
    for product_key in PRODUCTS:
        entry = dispositions.get(product_key)
        if not isinstance(entry, dict):
            raise ValueError(f"Falta la disposición de {PRODUCTS[product_key]['label']}.")
        values = {
            field: _number(entry.get(field), f"{PRODUCTS[product_key]['label']} · {label}", minimum=0, maximum=100)
            for field, label in (
                ("saleable_pct", "apta para comercialización (%)"),
                ("autoconsumption_pct", "autoconsumo/uso interno (%)"),
                ("inventory_pct", "inventario declarado (%)"),
            )
        }
        if sum(values.values()) > 100 + 1e-9:
            raise ValueError(f"La disposición total de {PRODUCTS[product_key]['label']} no puede superar 100%.")
        clean_dispositions[product_key] = values

    clean_lines = []
    ids = set()
    allocations = {key: 0.0 for key in PRODUCTS}
    for index, raw in enumerate(lines, start=1):
        label = f"Línea comercial {index}"
        if not isinstance(raw, dict):
            raise ValueError(f"{label}: debe ser un objeto.")
        line_id = _clean_text(raw.get("id", ""), f"{label} · identificador", 64)
        if not line_id or line_id in ids:
            raise ValueError(f"{label}: identificador vacío o repetido.")
        ids.add(line_id)
        product_key = raw.get("product_key")
        if product_key not in PRODUCTS:
            raise ValueError(f"{label}: producto de origen no válido.")
        quality = raw.get("quality")
        if quality not in QUALITIES:
            raise ValueError(f"{label}: calidad/presentación no válida.")
        compatible_qualities = {
            "flour": {"unspecified", "integral_flour", "fine_flour", "conventional_flour", "organic_pending", "organic_certified", "industrial_fraction", "other"},
            "seeds": {"unspecified", "seeds", "industrial_fraction", "other"},
            "byproducts": {"unspecified", "byproduct", "industrial_fraction", "other"},
        }
        if quality not in compatible_qualities[product_key]:
            raise ValueError(f"{label}: la calidad seleccionada no corresponde al producto de origen.")
        market = raw.get("market")
        if market not in MARKETS:
            raise ValueError(f"{label}: destino comercial no válido.")
        status = raw.get("status")
        if status not in STATUSES:
            raise ValueError(f"{label}: estado de validación no válido.")
        price_unit = raw.get("price_unit")
        if price_unit not in {"kg", "t"}:
            raise ValueError(f"{label}: la unidad del precio debe ser kg o t.")
        quote_currency = raw.get("currency")
        if not isinstance(quote_currency, str) or not re.fullmatch(r"[A-Z]{3,5}", quote_currency):
            raise ValueError(f"{label}: ingresá un código de moneda válido, por ejemplo USD o ARS.")
        if status == "verified" and not all(raw.get(key) for key in ("source", "quote_date", "source_url")):
            raise ValueError(f"{label}: para marcar el precio verificado/documentado se requiere fuente, fecha y enlace.")
        if quality == "organic_certified" and (
            status != "verified" or not raw.get("certification_url")
        ):
            raise ValueError(f"{label}: no declares calidad orgánica certificada sin certificación verificable.")

        price_value = _number(raw.get("price_value"), f"{label} · precio", maximum=1_000_000_000_000)
        clean = {
            "id": line_id,
            "product_key": product_key,
            "quality": quality,
            "market": market,
            "include_in_projection": raw.get("include_in_projection"),
            "allocation_pct": _number(raw.get("allocation_pct"), f"{label} · asignación (%)", maximum=100),
            "price_value": price_value,
            "price_unit": price_unit,
            "price_per_kg_normalized": _normalized_price_per_kg(price_value, price_unit, quote_currency),
            "price_conversion": conversion_trace(
                price_value, f"{quote_currency}/{price_unit}", f"{quote_currency}/kg"
            ),
            "currency": quote_currency,
            "presentation": _clean_text(raw.get("presentation", ""), f"{label} · presentación", _TEXT_LIMITS["presentation"]),
            "source": _clean_text(raw.get("source", ""), f"{label} · fuente", _TEXT_LIMITS["source"]),
            "counterparty": _clean_text(raw.get("counterparty", ""), f"{label} · comprador/proveedor", _TEXT_LIMITS["counterparty"]),
            "country": _clean_text(raw.get("country", ""), f"{label} · país", _TEXT_LIMITS["country"]),
            "quote_date": _validate_date(
                _clean_text(raw.get("quote_date", ""), f"{label} · fecha", _TEXT_LIMITS["quote_date"]),
                f"{label} · fecha de consulta/cotización",
                required=status in {"quoted", "verified"},
            ),
            "minimum_volume_kg": _number(raw.get("minimum_volume_kg", 0), f"{label} · volumen mínimo", maximum=1_000_000_000_000),
            "terms": _clean_text(raw.get("terms", ""), f"{label} · condiciones", _TEXT_LIMITS["terms"]),
            "status": status,
            "source_url": _validate_url(
                _clean_text(raw.get("source_url", ""), f"{label} · fuente URL", _TEXT_LIMITS["source_url"]),
                f"{label} · fuente",
                required=status == "verified",
            ),
            "certification_url": _validate_url(
                _clean_text(raw.get("certification_url", ""), f"{label} · certificación URL", _TEXT_LIMITS["certification_url"]),
                f"{label} · certificación",
                required=quality == "organic_certified",
            ),
            "fx_date": _validate_date(
                _clean_text(raw.get("fx_date", ""), f"{label} · fecha de cambio", _TEXT_LIMITS["fx_date"]),
                f"{label} · fecha del tipo de cambio",
            ),
            "fx_source": _clean_text(raw.get("fx_source", ""), f"{label} · fuente del cambio", _TEXT_LIMITS["fx_source"]),
        }
        if not isinstance(clean["include_in_projection"], bool):
            raise ValueError(f"{label}: indicá si esta referencia se incluye en el ingreso proyectado.")
        if status == "quoted" and not clean["counterparty"]:
            raise ValueError(f"{label}: para marcar una cotización recibida se requiere proveedor/comprador.")

        rate = raw.get("fx_to_project")
        if quote_currency == project_currency:
            if rate not in (None, 1, 1.0):
                raise ValueError(f"{label}: el tipo de cambio debe ser 1 cuando coincide con la moneda del proyecto.")
            clean["fx_to_project"] = 1.0
        else:
            if rate is None:
                raise ValueError(f"{label}: falta un tipo de cambio explícito a {project_currency}.")
            clean["fx_to_project"] = _number(rate, f"{label} · tipo de cambio a {project_currency}", minimum=0)
            if clean["fx_to_project"] == 0:
                raise ValueError(f"{label}: el tipo de cambio explícito debe ser mayor que cero.")
            if not clean["fx_date"] or not clean["fx_source"]:
                raise ValueError(f"{label}: documentá fecha y fuente del tipo de cambio explícito.")

        allocations[product_key] += clean["allocation_pct"]
        clean_lines.append(clean)

    for product_key, total in allocations.items():
        if total > 100 + 1e-9:
            raise ValueError(f"Las asignaciones de venta de {PRODUCTS[product_key]['label']} no pueden superar 100%.")
    return {"version": 1, "dispositions": clean_dispositions, "lines": clean_lines}


def simulate_commercial(
    parameters: dict[str, Any], profile: Any, project_currency: str
) -> dict[str, Any]:
    """Apply a channel mix as weighted legacy inputs, then use the unchanged engine formulas."""
    p = validate_parameters(parameters)
    commercial_profile = validate_commercial_profile(profile, project_currency)
    baseline = simulate(p)
    outputs = {
        key: baseline["industrial"][product["output_key"]]
        for key, product in PRODUCTS.items()
    }
    effective = copy.deepcopy(p)
    trace = []
    summaries = {}

    for product_key, product in PRODUCTS.items():
        disposition = commercial_profile["dispositions"][product_key]
        produced_kg = outputs[product_key]
        saleable_kg = produced_kg * disposition["saleable_pct"] / 100
        product_lines = [line for line in commercial_profile["lines"] if line["product_key"] == product_key]
        sold_kg = 0.0
        revenue = 0.0
        for line in product_lines:
            reference_kg = saleable_kg * line["allocation_pct"] / 100
            line_sold_kg = reference_kg if line["include_in_projection"] else 0.0
            entered_price_per_kg = line["price_per_kg_normalized"]
            project_price_per_kg = entered_price_per_kg * line["fx_to_project"]
            line_revenue = line_sold_kg * project_price_per_kg
            sold_kg += line_sold_kg
            revenue += line_revenue
            trace.append(
                {
                    **line,
                    "product_label": product["label"],
                    "quality_label": QUALITIES[line["quality"]],
                    "market_label": MARKETS[line["market"]],
                    "project_currency": project_currency,
                    "produced_kg": produced_kg,
                    "saleable_kg": saleable_kg,
                    "reference_quantity_kg": reference_kg,
                    "sold_kg": line_sold_kg,
                    "included_in_projection": line["include_in_projection"],
                    "price_per_kg_quote": entered_price_per_kg,
                    "price_per_kg_normalized": entered_price_per_kg,
                    "price_per_t_quote": entered_price_per_kg * 1000,
                    "price_project_per_kg": project_price_per_kg,
                    "price_project_per_t": project_price_per_kg * 1000,
                    "revenue_project_currency": line_revenue,
                }
            )

        saleable_pct = disposition["saleable_pct"]
        allocation_pct = sum(
            line["allocation_pct"] for line in product_lines if line["include_in_projection"]
        )
        effective[product["sales_key"]] = saleable_pct * allocation_pct / 100
        if sold_kg > 0:
            weighted_price = revenue / sold_kg
            effective[product["price_key"]] = weighted_price
            effective[f"{product['price_key']}_unit"] = "kg"
        summaries[product_key] = {
            "product": product["label"],
            "produced_kg": produced_kg,
            "saleable_pct": saleable_pct,
            "saleable_kg": saleable_kg,
            "sold_kg": sold_kg,
            "market_reference_kg": sum(
                saleable_kg * line["allocation_pct"] / 100 for line in product_lines
            ),
            "unsold_saleable_kg": max(0, saleable_kg - sold_kg),
            "autoconsumption_kg": produced_kg * disposition["autoconsumption_pct"] / 100,
            "inventory_kg": produced_kg * disposition["inventory_pct"] / 100,
            "unallocated_kg": max(
                0,
                produced_kg
                - sold_kg
                - produced_kg * disposition["autoconsumption_pct"] / 100
                - produced_kg * disposition["inventory_pct"] / 100,
            ),
            "revenue_project_currency": revenue,
            "allocation_pct_of_saleable": allocation_pct,
        }

    result = simulate(effective)
    result["commercial"]["market_trace"] = trace
    result["commercial"]["products"] = summaries
    result["commercial"]["project_currency"] = project_currency
    result["commercial"]["commercial_assumptions"] = [
        "Los precios por canal son supuestos de escenario y no cotizaciones verificadas salvo que el estado y la documentación indiquen lo contrario.",
        "La producción apta se reparte entre ventas, autoconsumo/uso interno, inventario declarado y volumen no asignado; las ventas por canal no pueden superar el volumen comercializable.",
        "Los precios en moneda distinta requieren tipo de cambio, fecha y fuente explícitos; el sistema no convierte monedas automáticamente.",
        "Una etiqueta orgánica certificada requiere un enlace documental y estado verificado; no supone que la certificación haya sido auditada por la aplicación.",
    ]
    return result