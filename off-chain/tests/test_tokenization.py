from types import SimpleNamespace
import os

import pytest
from pycardano import (
    AssetName,
    PaymentSigningKey,
    Transaction,
    TransactionBody,
    TransactionId,
    TransactionInput,
    TransactionWitnessSet,
    VerificationKeyWitness,
    ScriptHash,
)

from agroyield.tokenization import (
    TOKEN_EXPLORER,
    cip26_mapping,
    build_unsigned_mint,
    derive_agro_policy,
    inspect_transaction_confirmation,
    merge_wallet_witnesses,
    signed_transaction_body_hash,
    submit_signed_tx,
    transaction_body_hash,
    validate_token_config,
)
from giftcard.contract import OutputReference


def config(**overrides):
    values = {
        "name": "Pipanaco AgroToken",
        "symbol": "PIPA",
        "total_supply_tokens": 20_000,
        "decimals": 2,
        "funding_goal": 100_000,
        "token_price": 5,
        "economic_participation_pct": 10,
        "economic_right": "Participation description pending legal terms.",
        "milestones": ["Survey forest sectors"],
    }
    values.update(overrides)
    return values


def test_token_config_calculates_exact_ledger_supply_and_funding_alignment():
    validated = validate_token_config(config())
    assert validated["atomic_supply"] == 2_000_000
    assert validated["implied_funding_value"] == 100_000
    assert validated["funding_aligned"] is True


@pytest.mark.parametrize("overrides", [
    {"symbol": "too long symbol"},
    {"name": "x" * 33},
    {"total_supply_tokens": 0},
    {"decimals": 19},
    {"economic_right": ""},
])
def test_token_config_rejects_invalid_or_unaligned_inputs(overrides):
    with pytest.raises(ValueError):
        validate_token_config(config(**overrides))


def test_unaligned_funding_target_cannot_be_prepared():
    from agroyield.tokenization import build_unsigned_mint

    with pytest.raises(ValueError, match="coincidir"):
        build_unsigned_mint(
            config=config(funding_goal=99_999),
            wallet_address_hex="", context=None,
        )


def test_agro_policy_is_applied_from_generated_blueprint():
    script = derive_agro_policy(b"PIPA", 2_000_000, OutputReference(bytes(range(32)), 3))
    assert bytes(script)


@pytest.mark.needs_blueprint
def test_builds_unsigned_mint_and_locks_exact_asset_supply(context, wallet):
    prepared = build_unsigned_mint(
        config=config(),
        wallet_address_hex=wallet.address.to_primitive().hex(),
        context=context,
    )
    transaction = Transaction.from_cbor(bytes.fromhex(prepared["unsigned_tx_cbor"]))
    body = transaction.transaction_body
    policy = ScriptHash(bytes.fromhex(prepared["policy_id"]))
    asset_name = bytes.fromhex(prepared["asset_name_hex"])
    cardano_asset_name = AssetName(asset_name)
    assert body.mint[policy][cardano_asset_name] == 2_000_000
    seed = TransactionInput(TransactionId(bytes.fromhex(prepared["seed"]["tx_hash"])), prepared["seed"]["output_index"])
    assert seed in body.inputs
    assert body.collateral
    assert not transaction.transaction_witness_set.vkey_witnesses
    token_output = next(output for output in body.outputs if output.amount.multi_asset)
    assert token_output.amount.multi_asset[policy][cardano_asset_name] == 2_000_000


def test_cip30_witness_merge_preserves_body_and_rejects_empty_signature():
    unsigned = Transaction(TransactionBody(), TransactionWitnessSet(), True)
    private_key = PaymentSigningKey.generate()
    witness = VerificationKeyWitness(private_key.to_verification_key(), bytes(64))
    wallet_witnesses = TransactionWitnessSet(vkey_witnesses=[witness])
    merged_cbor = merge_wallet_witnesses(unsigned.to_cbor().hex(), wallet_witnesses.to_cbor().hex())
    merged = Transaction.from_cbor(bytes.fromhex(merged_cbor))
    assert transaction_body_hash(merged_cbor) == transaction_body_hash(unsigned.to_cbor().hex())
    assert len(merged.transaction_witness_set.vkey_witnesses) == 1
    with pytest.raises(ValueError, match="firma"):
        merge_wallet_witnesses(unsigned.to_cbor().hex(), TransactionWitnessSet().to_cbor().hex())
    assert signed_transaction_body_hash(merged_cbor) == transaction_body_hash(unsigned.to_cbor().hex())
    with pytest.raises(ValueError, match="testigos"):
        signed_transaction_body_hash(unsigned.to_cbor().hex())


def test_blockfrost_submit_uses_and_removes_temporary_signed_cbor(tmp_path):
    tx = Transaction(TransactionBody(), TransactionWitnessSet(), True)
    signing_key = PaymentSigningKey.generate()
    witness = VerificationKeyWitness(signing_key.to_verification_key(), bytes(64))
    signed = Transaction(tx.transaction_body, TransactionWitnessSet(vkey_witnesses=[witness]), True)
    body_hash = transaction_body_hash(signed.to_cbor().hex())
    observed = {}

    class Api:
        def transaction_submit(self, path):
            observed["path"] = path
            with open(path, "rb") as signed_file:
                observed["cbor"] = signed_file.read()
            return body_hash

    assert submit_signed_tx(SimpleNamespace(api=Api()), signed.to_cbor().hex()) == body_hash
    assert observed["cbor"] == signed.to_cbor()
    assert not os.path.exists(observed["path"])


def test_cip26_mapping_uses_asset_subject_and_static_fungible_metadata():
    name = config()["name"]
    subject = "ab" * 28 + name.encode("utf-8").hex()
    mapping = cip26_mapping(config(), subject)
    assert mapping == {
        "subject": subject,
        "name": {"sequenceNumber": 0, "value": name, "signatures": []},
        "description": {"sequenceNumber": 0, "value": config()["economic_right"], "signatures": []},
        "ticker": {"sequenceNumber": 0, "value": "PIPA", "signatures": []},
        "decimals": {"sequenceNumber": 0, "value": 2, "signatures": []},
    }
    with pytest.raises(ValueError, match="subject CIP-26"):
        cip26_mapping(config(), "not-an-asset-id")


def test_confirmation_requires_block_seed_spend_and_exact_asset_supply():
    tx_hash = "a" * 64
    expected = {
        "seed": {"tx_hash": "b" * 64, "output_index": 1},
        "asset_id": "policy.assetname",
        "asset_unit": "policyassetname",
        "atomic_supply": 2_000_000,
        "explorer_asset_url": f"{TOKEN_EXPLORER}policyassetname",
    }

    class Api:
        def transaction(self, _tx_hash):
            return SimpleNamespace(block="c" * 64, block_height=123)

        def transaction_utxos(self, _tx_hash):
            return SimpleNamespace(
                inputs=[SimpleNamespace(tx_hash="b" * 64, output_index=1)],
                outputs=[SimpleNamespace(amount=[SimpleNamespace(unit="policyassetname", quantity="2000000")])],
            )

    result = inspect_transaction_confirmation(SimpleNamespace(api=Api()), tx_hash, expected)
    assert result["status"] == "confirmed"
    assert result["block_height"] == 123
    assert result["explorer_tx_url"].endswith(tx_hash)

    class WrongApi(Api):
        def transaction_utxos(self, _tx_hash):
            return SimpleNamespace(
                inputs=[SimpleNamespace(tx_hash="b" * 64, output_index=1)],
                outputs=[SimpleNamespace(amount=[SimpleNamespace(unit="policyassetname", quantity="1")])],
            )

    mismatch = inspect_transaction_confirmation(SimpleNamespace(api=WrongApi()), tx_hash, expected)
    assert mismatch["status"] == "rejected"


def test_unconfirmed_transaction_is_not_reported_as_minted():
    class Api:
        def transaction(self, _tx_hash):
            return SimpleNamespace(block=None, block_height=None)

    result = inspect_transaction_confirmation(
        SimpleNamespace(api=Api()), "d" * 64,
        {"seed": {"tx_hash": "e" * 64, "output_index": 0}, "asset_id": "p.a", "asset_unit": "pa", "atomic_supply": 1},
    )
    assert result["status"] == "pending"