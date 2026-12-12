"""A full mint → lock → redeem round trip against a real local devnet (Yaci).

Runs only when explicitly enabled and only against a local devnet. Start one
with `just -f ../devnet/Justfile dev`, then set CARDANO_INIT_RUN_INTEGRATION=1
and select it with `pytest -m integration`.
"""

import os
import time
from urllib.parse import urlsplit

import pytest
from dotenv import dotenv_values
from pycardano import AssetName, Redeemer, TransactionBuilder, Unit

from giftcard.contract import (
    TTL_SLOTS,
    GiftCardContract,
    build_with_evaluation_retry,
    has_blueprint,
    is_evaluation_failure,
)
from giftcard.env import (
    DEFAULT_ENV_FILES,
    GiftCardEnv,
    create_context,
    topup_on_devnet,
    wallet_from_mnemonic,
)

RUN_INTEGRATION = os.environ.get("CARDANO_INIT_RUN_INTEGRATION", "").strip().lower() in {
    "1",
    "true",
    "yes",
}
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not RUN_INTEGRATION,
        reason="set CARDANO_INIT_RUN_INTEGRATION=1 to run against a local devnet",
    ),
]

# A throwaway devnet mnemonic, funded from the faucet. Never a real seed.
MNEMONIC = "test " * 23 + "sauce"
TIMEOUT_SECONDS = 120


def wait_for(find, timeout=TIMEOUT_SECONDS):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = find()
        if found:
            return found
        time.sleep(1)
    return find()


def _url(settings, key, default=""):
    return (settings.get(key) or default).strip().rstrip("/")


def _enabled(settings, key):
    return (settings.get(key) or "").strip().lower() in {"1", "true", "yes"}


def _is_loopback(url):
    parsed = urlsplit(url)
    return parsed.scheme in {"http", "https"} and parsed.hostname in {
        "localhost",
        "127.0.0.1",
        "::1",
    }


@pytest.fixture(scope="module")
def settings():
    """The dotenv files under the real environment, leaving `os.environ` untouched."""
    merged = {}
    for path in reversed(DEFAULT_ENV_FILES):
        merged.update(dotenv_values(path))
    merged.update(os.environ)
    return merged


# When the devnet test runner requires integration coverage, missing setup is a
# failure rather than a successful skip.
def test_blueprint_is_built_when_a_devnet_is_required(settings):
    require_devnet = _enabled(settings, "CARDANO_INIT_REQUIRE_DEVNET")
    indexer_url = _url(settings, "INDEXER_URL")
    if not indexer_url:
        if require_devnet:
            pytest.fail("CARDANO_INIT_REQUIRE_DEVNET is set but INDEXER_URL is missing.")
        pytest.skip("no devnet is live")
    if not _is_loopback(indexer_url):
        pytest.fail("Off-chain integration tests are restricted to a local devnet.")
    if not has_blueprint():
        if require_devnet:
            pytest.fail("Devnet is live but no blueprint: build the on-chain component first.")
        pytest.skip("needs a built blueprint")


@pytest.fixture(scope="module")
def devnet(settings):
    indexer_url = _url(settings, "INDEXER_URL")
    require_devnet = _enabled(settings, "CARDANO_INIT_REQUIRE_DEVNET")
    if not indexer_url:
        if require_devnet:
            pytest.fail("CARDANO_INIT_REQUIRE_DEVNET is set but INDEXER_URL is missing.")
        pytest.skip("needs a devnet (INDEXER_URL) and a built blueprint")
    if not _is_loopback(indexer_url):
        pytest.fail("Off-chain integration tests are restricted to a local devnet.")
    if not has_blueprint():
        if require_devnet:
            pytest.fail("Devnet is live but no blueprint: build the on-chain component first.")
        pytest.skip("needs a built blueprint")
    yaci_admin_url = _url(settings, "YACI_ADMIN_URL", "http://localhost:10000")
    if not _is_loopback(yaci_admin_url):
        pytest.fail("The Yaci faucet endpoint must use a loopback address.")
    env = GiftCardEnv(
        network="preprod",
        mnemonic=MNEMONIC,
        indexer_url=indexer_url,
        yaci_admin_url=yaci_admin_url,
    )
    context = create_context(env)
    wallet = wallet_from_mnemonic(MNEMONIC, env.cardano_network)
    before = len(context.utxos(wallet.address))
    # A small UTxO usable as collateral and a large one to spend.
    topup_on_devnet(env, wallet.address, 10)
    topup_on_devnet(env, wallet.address, 10_000)
    assert wait_for(lambda: len(context.utxos(wallet.address)) >= before + 2)
    return GiftCardContract(context), wallet


def create(contract, wallet, token_name):
    creation = build_with_evaluation_retry(
        lambda: contract.create_gift_card(token_name, 5_000_000, wallet)
    )
    contract.context.submit_tx(creation.tx)
    utxo = wait_for(lambda: contract.find_gift_card_utxo(creation.redeem_address))
    assert utxo is not None, "the create tx should produce a gift-card UTxO"
    return creation, utxo


def test_mints_locks_and_redeems_a_gift_card(devnet):
    contract, wallet = devnet
    creation, utxo = create(contract, wallet, "IntegrationGift")
    assert utxo.output.amount.multi_asset[creation.policy_id][AssetName(b"IntegrationGift")] == 1

    tx = build_with_evaluation_retry(lambda: contract.redeem_gift_card(utxo, wallet))
    contract.context.submit_tx(tx)

    assert wait_for(lambda: contract.find_gift_card_utxo(creation.redeem_address) is None)
    assert not any(
        creation.policy_id in u.output.amount.multi_asset
        for u in contract.context.utxos(wallet.address)
    )


def test_spending_without_burning_is_rejected(devnet):
    contract, wallet = devnet
    creation, utxo = create(contract, wallet, "UnburnedGift")
    scripts = contract.get_scripts(b"UnburnedGift", creation.seed)

    def spend_without_burning():
        builder = TransactionBuilder(contract.context)
        builder.add_script_input(utxo, script=scripts.redeem_script, redeemer=Redeemer(Unit()))
        builder.add_input_address(wallet.address)
        builder.build(change_address=wallet.address, auto_ttl_offset=TTL_SLOTS)

    with pytest.raises(Exception) as rejected:
        spend_without_burning()
    # Not just any failure: the redeem script itself must have refused the spend.
    assert is_evaluation_failure(rejected.value), rejected.value
    assert "spend" in str(rejected.value) and "3012" in str(rejected.value), rejected.value
