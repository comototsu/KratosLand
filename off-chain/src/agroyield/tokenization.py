"""Preprod-only native AgroToken minting with CIP-30 wallet signing."""

from __future__ import annotations

import json
import math
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pycardano import (
    Address,
    MultiAsset,
    Network,
    PlutusV3Script,
    PlutusData,
    RawPlutusData,
    Redeemer,
    Transaction,
    TransactionBuilder,
    TransactionOutput,
    TransactionWitnessSet,
    Value,
    min_lovelace,
    plutus_script_hash,
)
from pycardano.serialization import NonEmptyOrderedSet

from giftcard.contract import DEFAULT_BLUEPRINT_PATH, OutputReference
from giftcard.env import ConfigError, create_context, load_env
from giftcard.flat import apply_params

MAX_ASSET_QUANTITY = (1 << 63) - 1
MAX_TOKEN_NAME_BYTES = 32
MAX_DECIMALS = 18
TOKEN_EXPLORER = "https://preprod.cardanoscan.io/token/"


@dataclass
class Issue(PlutusData):
    """The single valid mint redeemer in the AgroToken Aiken policy."""

    CONSTR_ID = 0


def validate_token_config(config: Any) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise ValueError("La configuración del token debe ser un objeto.")
    name = config.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.encode("utf-8")) > MAX_TOKEN_NAME_BYTES:
        raise ValueError("El nombre del activo debe ocupar entre 1 y 32 bytes UTF-8.")
    symbol = config.get("symbol")
    if not isinstance(symbol, str) or not re.fullmatch(r"[A-Z0-9]{2,8}", symbol):
        raise ValueError("El símbolo debe contener de 2 a 8 letras ASCII mayúsculas o números.")
    supply = config.get("total_supply_tokens")
    if isinstance(supply, bool) or not isinstance(supply, int) or supply <= 0:
        raise ValueError("El suministro total debe ser un entero positivo.")
    decimals = config.get("decimals", 0)
    if isinstance(decimals, bool) or not isinstance(decimals, int) or not 0 <= decimals <= MAX_DECIMALS:
        raise ValueError(f"Los decimales deben ser un entero entre 0 y {MAX_DECIMALS}.")
    atomic_supply = supply * (10**decimals)
    if atomic_supply > MAX_ASSET_QUANTITY:
        raise ValueError("El suministro expresado en unidades mínimas excede el límite de Cardano.")
    goal = _finite_number(config.get("funding_goal"), "El objetivo de financiación", minimum=0, exclusive=True)
    price = _finite_number(config.get("token_price"), "El precio de referencia del token", minimum=0, exclusive=True)
    participation = _finite_number(
        config.get("economic_participation_pct"), "La participación económica de referencia", minimum=0, maximum=100
    )
    use_of_funds = _text(config.get("use_of_funds", ""), "El uso previsto de fondos", 500, required=False)
    economic_right = _text(config.get("economic_right", ""), "La descripción del derecho económico", 500)
    milestones = config.get("milestones", [])
    if not isinstance(milestones, list) or len(milestones) > 20:
        raise ValueError("Se permiten hasta 20 hitos del proyecto.")
    cleaned_milestones = [_text(item, "Cada hito", 160) for item in milestones]
    implied_funding_value = supply * price
    funding_difference = implied_funding_value - goal
    return {
        "name": name.strip(),
        "symbol": symbol,
        "total_supply_tokens": supply,
        "decimals": decimals,
        "atomic_supply": atomic_supply,
        "funding_goal": goal,
        "token_price": price,
        "implied_funding_value": implied_funding_value,
        "funding_difference": funding_difference,
        "funding_aligned": math.isclose(implied_funding_value, goal, rel_tol=1e-9, abs_tol=0.01),
        "economic_participation_pct": participation,
        "use_of_funds": use_of_funds,
        "economic_right": economic_right,
        "milestones": cleaned_milestones,
    }


def _finite_number(value: Any, label: str, *, minimum: float, maximum: float | None = None, exclusive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} debe ser un número finito.")
    if (value <= minimum if exclusive else value < minimum) or (maximum is not None and value > maximum):
        suffix = f" y no superar {maximum}" if maximum is not None else ""
        raise ValueError(f"{label} debe ser mayor que {minimum}{suffix}.")
    return float(value)


def _text(value: Any, label: str, limit: int, *, required: bool = True) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} debe ser texto.")
    cleaned = value.strip()
    if required and not cleaned:
        raise ValueError(f"{label} es obligatorio.")
    if len(cleaned) > limit:
        raise ValueError(f"{label} no puede superar {limit} caracteres.")
    return cleaned


def preprod_context():
    """Create a read/build context without requiring or deriving a wallet key."""
    try:
        env = load_env(require_mnemonic=False, include_mnemonic=False)
    except ConfigError as error:
        raise ValueError("Falta configurar Blockfrost/Demeter en off-chain/.env.local.") from error
    if env.network != "preprod":
        raise ValueError("La emisión del MVP solo está habilitada cuando CARDANO_NETWORK=preprod.")
    if env.indexer_url and "preprod" not in (urlsplit(env.indexer_url).hostname or "").casefold():
        raise ValueError("INDEXER_URL debe identificar explícitamente Preprod; dejala vacía para Demeter.")
    return env, create_context(env)


def derive_agro_policy(token_name: bytes, total_supply: int, seed_ref: OutputReference, blueprint_path: Path = DEFAULT_BLUEPRINT_PATH) -> PlutusV3Script:
    if not isinstance(token_name, bytes) or not 1 <= len(token_name) <= MAX_TOKEN_NAME_BYTES:
        raise ValueError("El nombre del activo debe ocupar entre 1 y 32 bytes.")
    if isinstance(total_supply, bool) or not isinstance(total_supply, int) or not 0 < total_supply <= MAX_ASSET_QUANTITY:
        raise ValueError("El suministro on-chain debe ser un entero positivo dentro del límite del ledger.")
    if not blueprint_path.is_file():
        raise FileNotFoundError("Falta blueprint/plutus.json; ejecutá `just build` antes de preparar el token.")
    blueprint = json.loads(blueprint_path.read_text(encoding="utf-8"))
    matches = [
        item for item in blueprint.get("validators", [])
        if item.get("title") == "agro_token.mint" or item.get("title", "").endswith(".agro_token.mint")
    ]
    if len(matches) != 1:
        raise ValueError("El blueprint debe contener exactamente un validator agro_token.mint.")
    applied = apply_params(bytes.fromhex(matches[0]["compiledCode"]), [
        RawPlutusData(token_name).to_cbor(),
        RawPlutusData(total_supply).to_cbor(),
        seed_ref.to_cbor(),
    ])
    return PlutusV3Script(applied)


def build_unsigned_mint(
    *,
    config: dict[str, Any],
    wallet_address_hex: str,
    context: Any,
    blueprint_path: Path = DEFAULT_BLUEPRINT_PATH,
) -> dict[str, Any]:
    """Build an unsigned one-shot Plutus mint transaction for a CIP-30 wallet."""
    validated = validate_token_config(config)
    if not validated["funding_aligned"]:
        raise ValueError("El objetivo de financiación debe coincidir con precio por token × suministro total.")
    if not isinstance(wallet_address_hex, str) or not re.fullmatch(r"[0-9a-fA-F]+", wallet_address_hex):
        raise ValueError("La wallet no proporcionó una dirección Cardano válida.")
    address = Address.from_primitive(bytes.fromhex(wallet_address_hex))
    if address.network != Network.TESTNET:
        raise ValueError("La dirección conectada no corresponde a una red de pruebas.")
    utxos = context.utxos(address)
    if not utxos:
        raise ValueError("La wallet no tiene UTxOs en Preprod; financiá la dirección con ADA de prueba.")
    ada_only_utxos = [item for item in utxos if not item.output.amount.multi_asset]
    if len(ada_only_utxos) < 2:
        raise ValueError(
            "El mint Plutus requiere dos UTxOs separadas de solo ADA: una como semilla de emisión y otra para colateral."
        )
    seed_utxo = ada_only_utxos[0]
    seed = OutputReference(seed_utxo.input.transaction_id.payload, seed_utxo.input.index)
    token_name = validated["name"].encode("utf-8")
    script = derive_agro_policy(token_name, validated["atomic_supply"], seed, blueprint_path)
    policy_id = plutus_script_hash(script)
    asset = MultiAsset.from_primitive({policy_id.payload: {token_name: validated["atomic_supply"]}})
    output = TransactionOutput(address, Value(0, asset))
    output.amount.coin = min_lovelace(context, output)
    builder = TransactionBuilder(context)
    builder.add_input(seed_utxo)
    builder.add_input_address(address)
    builder.mint = asset
    builder.add_minting_script(script, Redeemer(Issue()))
    builder.add_output(output)
    body = builder.build(
        change_address=address,
        auto_validity_start_offset=-2,
        auto_ttl_offset=300,
    )
    unsigned_tx = Transaction(body, builder.build_witness_set(), True)
    return {
        "unsigned_tx_cbor": unsigned_tx.to_cbor().hex(),
        "tx_body_hash": body.hash().hex(),
        "policy_id": policy_id.payload.hex(),
        "asset_name_hex": token_name.hex(),
        "asset_id": f"{policy_id.payload.hex()}.{token_name.hex()}",
        "asset_unit": f"{policy_id.payload.hex()}{token_name.hex()}",
        "atomic_supply": validated["atomic_supply"],
        "display_supply": validated["total_supply_tokens"],
        "decimals": validated["decimals"],
        "seed": {"tx_hash": seed.transaction_id.hex(), "output_index": seed.output_index},
        "explorer_asset_url": f"{TOKEN_EXPLORER}{policy_id.payload.hex()}{token_name.hex()}",
        "network": "preprod",
    }


def merge_wallet_witnesses(unsigned_tx_cbor: str, wallet_witness_cbor: str) -> str:
    """Merge only CIP-30 vkey witnesses into the unchanged backend-built transaction."""
    if not _is_hex(unsigned_tx_cbor) or not _is_hex(wallet_witness_cbor):
        raise ValueError("La wallet devolvió CBOR hexadecimal inválido.")
    tx = Transaction.from_cbor(bytes.fromhex(unsigned_tx_cbor))
    wallet_witnesses = TransactionWitnessSet.from_cbor(bytes.fromhex(wallet_witness_cbor))
    signatures = list(wallet_witnesses.vkey_witnesses or [])
    if not signatures:
        raise ValueError("La wallet no devolvió una firma de clave pública.")
    original = tx.transaction_witness_set
    merged = list(original.vkey_witnesses or [])
    seen = {witness.vkey.hash().payload for witness in merged}
    for witness in signatures:
        key_hash = witness.vkey.hash().payload
        if key_hash not in seen:
            merged.append(witness)
            seen.add(key_hash)
    if not merged:
        raise ValueError("No se encontraron firmas para la transacción.")
    original.vkey_witnesses = NonEmptyOrderedSet(merged)
    return tx.to_cbor().hex()


def transaction_body_hash(tx_cbor: str) -> str:
    if not _is_hex(tx_cbor):
        raise ValueError("La wallet devolvió CBOR hexadecimal inválido.")
    tx = Transaction.from_cbor(bytes.fromhex(tx_cbor))
    return tx.transaction_body.hash().hex()


def signed_transaction_body_hash(tx_cbor: str) -> str:
    if not _is_hex(tx_cbor):
        raise ValueError("La transacción firmada no es CBOR hexadecimal válido.")
    tx = Transaction.from_cbor(bytes.fromhex(tx_cbor))
    if not tx.transaction_witness_set.vkey_witnesses:
        raise ValueError("La wallet no agregó testigos de clave pública a la transacción.")
    return tx.transaction_body.hash().hex()


def submit_signed_tx(context: Any, signed_tx_cbor: str) -> str:
    """Submit signed CBOR through the already-configured Preprod Blockfrost API."""
    signed_transaction_body_hash(signed_tx_cbor)
    try:
        with tempfile.NamedTemporaryFile(suffix=".cbor") as signed_file:
            signed_file.write(bytes.fromhex(signed_tx_cbor))
            signed_file.flush()
            tx_hash = context.api.transaction_submit(signed_file.name)
    except Exception as error:
        status = getattr(error, "status_code", None)
        status_note = f" (HTTP {status})" if isinstance(status, int) else ""
        raise ValueError(f"El endpoint Blockfrost/Preprod no aceptó el envío{status_note}.") from None
    if not isinstance(tx_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", tx_hash):
        raise ValueError("Blockfrost/Preprod no devolvió un identificador de transacción válido.")
    return tx_hash.lower()


def _is_hex(value: Any) -> bool:
    return isinstance(value, str) and len(value) % 2 == 0 and bool(re.fullmatch(r"[0-9a-fA-F]+", value))


def cip26_mapping(config: dict[str, Any], subject: str) -> dict[str, Any]:
    """Create the off-chain CIP-26 mapping for the already-confirmed native asset."""
    validated = validate_token_config(config)
    if not isinstance(subject, str) or not re.fullmatch(r"[0-9a-fA-F]{56}(?:[0-9a-fA-F]{2}){0,32}", subject):
        raise ValueError("El subject CIP-26 debe ser policy ID seguido del nombre de activo en hexadecimal.")
    def property_entry(value: Any) -> dict[str, Any]:
        return {"sequenceNumber": 0, "value": value, "signatures": []}

    return {
        "subject": subject.lower(),
        "name": property_entry(validated["name"]),
        "description": property_entry(validated["economic_right"]),
        "ticker": property_entry(validated["symbol"]),
        "decimals": property_entry(validated["decimals"]),
    }


def inspect_transaction_confirmation(context: Any, tx_hash: str, expected: dict[str, Any]) -> dict[str, Any]:
    """Return confirmed only when Blockfrost sees the expected seed spend and asset output."""
    if not re.fullmatch(r"[0-9a-fA-F]{64}", tx_hash or ""):
        raise ValueError("El identificador de transacción no tiene formato válido.")
    try:
        transaction = context.api.transaction(tx_hash)
    except Exception as error:
        status = getattr(error, "status_code", None)
        if status == 404 or "Not Found" in str(error):
            return {"status": "pending", "tx_hash": tx_hash}
        raise ValueError("No se pudo consultar la transacción en Blockfrost/Preprod.") from None
    block_height = _field(transaction, "block_height")
    block_hash = _field(transaction, "block")
    if not block_height or not block_hash:
        return {"status": "pending", "tx_hash": tx_hash}
    try:
        utxos = context.api.transaction_utxos(tx_hash)
    except Exception:
        return {"status": "pending", "tx_hash": tx_hash}
    seed = expected["seed"]
    inputs = _field(utxos, "inputs", []) or []
    seed_spent = any(
        _field(item, "tx_hash", _field(item, "transaction_id")) == seed["tx_hash"]
        and int(_field(item, "output_index", _field(item, "tx_index", -1))) == seed["output_index"]
        for item in inputs
    )
    outputs = _field(utxos, "outputs", []) or []
    asset_id = expected["asset_unit"]
    minted_amount_found = any(
        _field(amount, "unit") == asset_id
        and int(_field(amount, "quantity", 0)) == int(expected["atomic_supply"])
        for output in outputs
        for amount in (_field(output, "amount", []) or [])
    )
    if not seed_spent or not minted_amount_found:
        return {
            "status": "rejected",
            "tx_hash": tx_hash,
            "reason": "La transacción confirmada no coincide con la UTxO semilla y el suministro preparados.",
        }
    return {
        "status": "confirmed",
        "tx_hash": tx_hash,
        "block": block_hash,
        "block_height": int(block_height),
        "asset_id": asset_id,
        "atomic_supply": int(expected["atomic_supply"]),
        "explorer_tx_url": f"https://preprod.cardanoscan.io/transaction/{tx_hash}",
        "explorer_asset_url": expected["explorer_asset_url"],
    }


def _field(value: Any, key: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(key, default)
    return getattr(value, key, default)